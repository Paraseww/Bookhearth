"""Checks extraction completeness on the test library: every book through Echo's real upload and extraction.

    cd backend && .venv/bin/python scripts/check_library.py            # check every book
    .venv/bin/python scripts/check_library.py --fetch                  # download missing books first
    .venv/bin/python scripts/check_library.py --only quantum --max-chapters 3

The library lives in ``storage/eval/library/`` (git-ignored): ``library.json`` lists each book
(``name``, ``file``, ``url`` or ``local``, ``license``, ``covers``: what kind of edge case it is).
For each book the script detects its chapters (rules, no AI), extracts every chapter with Docling and the
completeness guard (no Claude), and prints per book: chapters, coverage before -> after, what is
really missing (``not_lost``), passages put back, pictures added, duplicates removed and notes.
It also checks that the guard never removed text the extraction had (neighbour blocks aside).
Exit code 1 when any chapter is below its bar: text pages 99.5%, chapters with OCR pages 97%.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.request
from typing import Dict, List, Optional

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

TEXT_BAR = 0.995
OCR_BAR = 0.97
LIBRARY = os.path.join(os.path.dirname(__file__), "..", "storage", "eval", "library")


def chapter_problems(record: Dict, removed_input: Optional[List[str]] = None) -> List[str]:
    """Why a chapter fails the library check ([] = it passes)."""
    if record.get("error"):
        return [f"guard error: {record['error']}"]
    problems = [f"guard removed text: {r}" for r in removed_input or []]
    if "not_lost" not in record:  # a front section shown as its contents page only
        return problems
    bar = OCR_BAR if record.get("ocr_pages") else TEXT_BAR
    if record["not_lost"] < bar:
        problems.append(f"not_lost {record['not_lost']} < {bar}")
    return problems


def removed_input(before: str, after: str, trimmed: Optional[List[str]] = None) -> List[str]:
    """Paragraphs (4+ words) the extraction had that the guarded text lost entirely, as their first words;
    blocks the guard trimmed on purpose as the neighbour chapter's text (``trimmed``) aside."""
    from app.services.completeness import _chapter_words
    from app.services.finding.spots import blocks_with_spans

    have = {tuple(g) for g in _grams4([w.norm for w in _chapter_words(after)])}
    lost = []
    for _, _, block in blocks_with_spans(before):
        words = [w.norm for w in _chapter_words(block)]
        if len(words) >= 4 and not any(tuple(g) in have for g in _grams4(words)):
            first = " ".join(words[:4])
            if first not in (trimmed or []):
                lost.append(first)
    return lost


def _grams4(norms: List[str]) -> List[List[str]]:
    return [norms[i:i + 4] for i in range(len(norms) - 3)]


def _fetch(entry: Dict) -> None:
    path = os.path.join(LIBRARY, entry["file"])
    if os.path.exists(path) or not entry.get("url"):
        return
    print(f"  downloading {entry['name']} ...")
    request = urllib.request.Request(entry["url"], headers={"User-Agent": "echo-library-check"})
    with urllib.request.urlopen(request, timeout=120) as response, open(path + ".part", "wb") as out:
        shutil.copyfileobj(response, out)
    os.replace(path + ".part", path)


def _check_pdf(path: str, storage: str, max_chapters: int) -> List[Dict]:
    from app.services import completeness
    from app.services.docling_service import DoclingService
    from app.services.pdf_service import PDFService

    book_id = "lib" + re.sub(r"\W", "", os.path.basename(path))[:12].lower()
    _meta, chapters = PDFService(storage_dir=storage).extract_book(path, os.path.basename(path), book_id=book_id)
    svc = DoclingService(storage_dir=storage)
    inputs: Dict[str, str] = {}
    original = completeness.guard

    def remember(text, *a, **k):
        inputs["last"] = text
        return original(text, *a, **k)

    completeness.guard = remember
    rows = []
    try:
        for ch in chapters[:max_chapters]:
            inputs.pop("last", None)
            t = time.time()
            res = svc.enhance_chapter(book_id, ch.id, path, ch.start_page, ch.end_page, title=ch.title,
                                      start_marker=ch.start_marker, end_marker=ch.end_marker, kind=ch.kind or "chapter")
            record_path = re.sub(r"\.md$", ".complete.json", svc._cache_path(book_id, ch.id))
            record = json.load(open(record_path)) if os.path.exists(record_path) else {"error": "no record"}
            removed = removed_input(inputs["last"], res["enhanced_layout_text"], record.get("trimmed")) \
                if "last" in inputs else []
            rows.append({"title": ch.title, "record": record, "removed": removed[:3], "seconds": round(time.time() - t, 1)})
    finally:
        completeness.guard = original
    return rows


def _check_epub(path: str) -> List[Dict]:
    from app.services.epub_book import read_epub

    t = time.time()
    book = read_epub(path)
    return [{"title": s.title, "record": s.record, "removed": [], "seconds": round(time.time() - t, 1)}
            for s in book.sections]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true", help="download books missing from the library first")
    parser.add_argument("--only", help="check only books whose name contains this")
    parser.add_argument("--max-chapters", type=int, default=10_000)
    parser.add_argument("--keep", help="keep each book's extracted texts and records in this folder")
    args = parser.parse_args()

    with open(os.path.join(LIBRARY, "library.json"), encoding="utf-8") as f:
        entries = json.load(f)
    failed = 0
    for entry in entries:
        if args.only and args.only.lower() not in entry["name"].lower():
            continue
        if args.fetch:
            _fetch(entry)
        path = os.path.join(LIBRARY, entry["file"])
        if not os.path.exists(path):
            print(f"\n{entry['name']}: file missing ({entry['file']}); run with --fetch")
            continue
        storage = os.path.join(args.keep, re.sub(r"\W+", "-", entry["name"])) if args.keep else \
            tempfile.mkdtemp(prefix="echo-library-")
        os.makedirs(storage, exist_ok=True)
        started = time.time()
        try:
            rows = _check_epub(path) if path.lower().endswith(".epub") else _check_pdf(path, storage, args.max_chapters)
        except Exception as e:
            print(f"\n{entry['name']}: FAILED to read: {e}")
            failed += 1
            continue
        finally:
            if not args.keep:
                shutil.rmtree(storage, ignore_errors=True)
        print(f"\n{entry['name']}  ({entry.get('covers', '')}; {len(rows)} sections, {time.time() - started:.0f} s)")
        for row in rows:
            r = row["record"]
            problems = chapter_problems(r, row["removed"])
            failed += bool(problems)
            mark = "FAIL" if problems else "ok  "
            print(f"  {mark} {row['title'][:44]:44} {r.get('coverage_before', r.get('book_coverage_before', '-'))!s:>6} -> "
                  f"{r.get('coverage', '-')!s:>6}  not_lost {r.get('not_lost', '-')!s:>6}  "
                  f"+{r.get('gaps_repaired', 0)} text  +{r.get('pictures_added', 0)} pic  "
                  f"-{r.get('duplicates_removed', 0)} dup  ocr {r.get('ocr_pages', 0)}")
            for p in problems:
                print(f"       ! {p}")
            for n in (r.get("notes") or [])[:3]:
                if "read differently" not in n:
                    print(f"       · {n[:110]}")
    print(f"\n{'FAILED' if failed else 'PASSED'}: {failed} section(s) below the bar")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
