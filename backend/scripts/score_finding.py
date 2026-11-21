"""Score the finding detectors against a known answer.

    backend/.venv/bin/python backend/scripts/score_finding.py --truth T.md --ocr O.md [--detectors a b]
        [--pdf scan.pdf [--pages 3-9]]

``--pdf`` / ``--pages`` give the detectors that read the page pictures the chapter's PDF and pages
(1-based, inclusive; default all pages of the PDF).

The truth (correct chapter text) and the OCR text (Echo's extraction) are aligned word by word
(difflib, normalised so heading levels, list markers, quote styles and spacing don't count).
That gives an answer key of errors as character spans in the OCR text:

- word errors: ``replace`` / ``extra`` words, and ``missing`` words (a point, matched within one word);
- layout errors: ``split`` (an OCR block boundary where the truth has none; a title split into two
  headings counts once), ``heading`` (a heading in one text is plain text in the other), ``moved``
  (truth text that turns up elsewhere in the OCR text, e.g. a list item moved into a Notes block).

Each detector runs on the OCR text. An error is found when any spot overlaps it; a spot is a hit
when it overlaps any error. Spots are matched only against errors of their own kind (a word spot
never finds a layout error and the other way round). Recall = found / errors, precision = hit
spots / spots, per detector and for the union, for word and layout separately.
"""
import argparse
import difflib
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.finding import DEFAULT_DETECTORS, DETECTORS, combine, finish  # noqa: E402
from app.services.finding.regions import is_region  # noqa: E402
from app.services.finding.spots import LAYOUT, WORD, blocks_with_spans  # noqa: E402

MOVE_MIN_WORDS = 3  # a moved run has at least this many words (shorter runs match by chance)...
MOVE_MIN_SHARE = 0.6  # ...and this share of them found again elsewhere (room for OCR slips inside)
CONTEXT_WORDS = 3  # words of context on each side in the printed lists

_EDGE = "\"'“”‘’()[]{}<>*_.,;:!?…—–-·•#|"
_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})


@dataclass
class Tok:
    norm: str
    start: int
    end: int
    block: int


def tokens(text: str) -> Tuple[List[Tok], List[Tuple[int, int, str]]]:
    """Normalised words with their spans and block numbers, plus the blocks."""
    blocks = list(blocks_with_spans(text))
    toks = []
    for index, (b_start, _, block) in enumerate(blocks):
        for m in re.finditer(r"\S+", block):
            raw = m.group().translate(_QUOTES)
            norm = raw.strip(_EDGE)
            if norm:
                start = b_start + m.start() + raw.index(norm)
                toks.append(Tok(norm, start, start + len(norm), index))
    return toks, blocks


def _error(kind: str, what: str, start: int, end: int, window: Optional[Tuple[int, int]] = None,
           truth: str = "", ocr: str = "") -> Dict[str, Any]:
    return {"kind": kind, "what": what, "start": start, "end": end,
            "window": window or (start, end), "truth": truth, "ocr": ocr}


def _word_errors(tt: List[Tok], ot: List[Tok], ops, ocr: str) -> List[Dict[str, Any]]:
    errors = []
    for op, a, b, c, d in ops:
        truth = " ".join(t.norm for t in tt[a:b])
        if op == "delete":
            prev = ot[c - 1] if c > 0 else None
            nxt = ot[c] if c < len(ot) else None
            at = prev.end if prev else (nxt.start if nxt else 0)
            window = (prev.start if prev else at, nxt.end if nxt else at)
            errors.append(_error(WORD, "missing", at, at, window, truth=truth))
        elif op in ("replace", "insert"):
            start, end = ot[c].start, ot[d - 1].end
            window = (start, end)
            if op == "insert":
                # An extra copy of a neighbouring word ("3 3"): either copy may be the extra one.
                if c > 0 and ot[c - 1].norm == ot[c].norm:
                    window = (ot[c - 1].start, end)
                if d < len(ot) and ot[d].norm == ot[d - 1].norm:
                    window = (window[0], ot[d].end)
            errors.append(_error(WORD, "extra" if op == "insert" else "replace", start, end, window,
                                 truth=truth, ocr=ocr[start:end]))
    return errors


def _find_moves(tt: List[Tok], ot: List[Tok], ops) -> List[Tuple[int, int, list]]:
    """``(truth op index, ocr op index, sub-opcodes)`` for runs of truth words found elsewhere."""
    moves, used = [], set()
    for i, (_, a, b, _, _) in enumerate(ops):
        if ops[i][0] not in ("delete", "replace") or b - a < MOVE_MIN_WORDS:
            continue
        for j, (op2, _, _, c, d) in enumerate(ops):
            if j == i or j in used or op2 not in ("insert", "replace") or d - c < MOVE_MIN_WORDS:
                continue
            sub = difflib.SequenceMatcher(None, [t.norm for t in tt[a:b]], [t.norm for t in ot[c:d]], autojunk=False)
            matched = sum(m.size for m in sub.get_matching_blocks())
            if matched >= max(MOVE_MIN_WORDS, MOVE_MIN_SHARE * (b - a)):
                moves.append((i, j, sub.get_opcodes()))
                used.update((i, j))
                break
    return moves


def answer_key(truth: str, ocr: str) -> List[Dict[str, Any]]:
    """Every difference between ``truth`` and ``ocr``, as spans in ``ocr``, in text order."""
    tt, t_blocks = tokens(truth)
    ot, o_blocks = tokens(ocr)
    sm = difflib.SequenceMatcher(None, [t.norm for t in tt], [t.norm for t in ot], autojunk=False)
    ops = sm.get_opcodes()

    errors: List[Dict[str, Any]] = []
    moved_ops = set()
    for i, j, sub in _find_moves(tt, ot, ops):
        moved_ops.update((i, j))
        a, c, d = ops[i][1], ops[j][3], ops[j][4]
        errors.append(_error(LAYOUT, "moved", ot[c].start, ot[d - 1].end, ocr=ocr[ot[c].start:ot[d - 1].end]))
        # Inside the moved run, words that still differ are word errors; text around it is part of the move.
        # A replacement at the edge of the run may include surrounding text ("Notes"): keep only
        # as many OCR words as truth words, on the side next to the moved text.
        inner = []
        for op, a1, a2, c1, c2 in sub:
            if op != "replace":
                continue
            if a1 == 0:
                c1 = max(c1, c2 - (a2 - a1))
            if a2 == ops[i][2] - a:
                c2 = min(c2, c1 + (a2 - a1))
            inner.append((op, a + a1, a + a2, c + c1, c + c2))
        errors.extend(_word_errors(tt, ot, inner, ocr))
    errors.extend(_word_errors(tt, ot, [op for k, op in enumerate(ops) if k not in moved_ops], ocr))

    # Which truth word each OCR word stands for (equal runs, and same-length replacements).
    to_truth: Dict[int, int] = {}
    for k, (op, a, b, c, d) in enumerate(ops):
        if op == "equal" or (op == "replace" and b - a == d - c and k not in moved_ops):
            to_truth.update({c + n: a + n for n in range(d - c)})
    errors.extend(_layout_errors(tt, ot, t_blocks, o_blocks, to_truth, ocr))
    return sorted(errors, key=lambda e: (e["start"], e["end"]))


def _is_heading(block: str) -> bool:
    return block.startswith("#")


def _layout_errors(tt, ot, t_blocks, o_blocks, to_truth, ocr) -> List[Dict[str, Any]]:
    errors = []
    by_block: Dict[int, List[int]] = {}
    for n, tok in enumerate(ot):
        by_block.setdefault(tok.block, []).append(n)
    numbers = sorted(by_block)
    for b1, b2 in zip(numbers, numbers[1:], strict=False):
        first = [n for n in by_block[b1] if n in to_truth]
        second = [n for n in by_block[b2] if n in to_truth]
        if first and second and tt[to_truth[first[-1]]].block == tt[to_truth[second[0]]].block:
            start, end = ot[by_block[b1][-1]].start, ot[by_block[b2][0]].end
            errors.append(_error(LAYOUT, "split", start, end, ocr=ocr[start:end]))
    for b, members in by_block.items():
        mapped = [tt[to_truth[n]].block for n in members if n in to_truth]
        if not mapped:
            continue
        t_block = max(set(mapped), key=mapped.count)
        if _is_heading(o_blocks[b][2]) != _is_heading(t_blocks[t_block][2]):
            start, end = o_blocks[b][0], o_blocks[b][1]
            errors.append(_error(LAYOUT, "heading", start, end, ocr=ocr[start:end]))
    return errors


def hits(spot: Dict[str, Any], error: Dict[str, Any]) -> bool:
    """A spot matches an error when the spans overlap (a missing-word point: within one word)."""
    a, b = error.get("window") or (error["start"], error["end"])
    s, e = spot["start"], spot["end"]
    if s == e or a == b:
        return a <= e and s <= b
    return s < b and a < e


def score(errors: List[Dict[str, Any]], spots: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Recall and precision for word and layout errors, plus the missed errors and false alarms."""
    result: Dict[str, Any] = {}
    for kind in (WORD, LAYOUT):
        errs = [e for e in errors if e["kind"] == kind]
        mine = [s for s in spots if s["kind"] == kind]
        found = sum(1 for e in errs if any(hits(s, e) for s in mine))
        hit = sum(1 for s in mine if any(hits(s, e) for e in errs))
        result[kind] = {
            "errors": len(errs), "found": found, "spots": len(mine), "hits": hit,
            "recall": found / len(errs) if errs else 1.0,
            "precision": hit / len(mine) if mine else 1.0,
        }
    result["missed"] = [e for e in errors if not any(hits(s, e) for s in spots if s["kind"] == e["kind"])]
    result["false_alarms"] = [s for s in spots if not any(hits(s, e) for e in errors if e["kind"] == s["kind"])]
    return result


def snippet(text: str, start: int, end: int) -> str:
    """The span in ``[...]`` with a few words around it, on one line."""
    before = " ".join(text[:start].split()[-CONTEXT_WORDS:])
    after = " ".join(text[end:].split()[:CONTEXT_WORDS])
    middle = " ".join(text[start:end].split()) if end > start else "^"
    return f"{before} [{middle}] {after}".strip()


def _row(name: str, r: Dict[str, Any]) -> str:
    return (f"  {name:<14} {r['found']:>3}/{r['errors']:<3} found   recall {r['recall']:6.1%}   "
            f"{r['hits']:>3}/{r['spots']:<3} spots hit   precision {r['precision']:6.1%}")


def parse_pages(spec: Optional[str], pdf_path: str) -> List[int]:
    """``"3-9"`` -> ``[3, ..., 9]``, ``"4"`` -> ``[4]``; ``None`` -> every page of the PDF."""
    if spec:
        first, _, last = spec.partition("-")
        return list(range(int(first), int(last or first) + 1))
    import pypdfium2

    pdf = pypdfium2.PdfDocument(pdf_path)
    try:
        return list(range(1, len(pdf) + 1))
    finally:
        pdf.close()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--truth", required=True)
    parser.add_argument("--ocr", required=True)
    parser.add_argument("--detectors", nargs="+", default=list(DEFAULT_DETECTORS), choices=list(DETECTORS))
    parser.add_argument("--pdf", help="the chapter's PDF, for detectors that read the page pictures")
    parser.add_argument("--pages", help="the chapter's pages in the PDF, e.g. 3-9 (default: all)")
    args = parser.parse_args(argv)
    with open(args.truth, encoding="utf-8") as f:
        truth = f.read()
    with open(args.ocr, encoding="utf-8") as f:
        ocr = f.read()

    errors = answer_key(truth, ocr)
    context: Dict[str, Any] = {"ocr_path": args.ocr}
    if args.pdf:
        context["pdf_path"] = args.pdf
        context["pages"] = parse_pages(args.pages, args.pdf)
    per_detector, seconds = {}, {}
    for name in args.detectors:
        started = time.perf_counter()
        per_detector[name] = DETECTORS[name](ocr, context)
        seconds[name] = time.perf_counter() - started
    union = finish([s for spots in per_detector.values() for s in spots])
    results = {name: score(errors, spots) for name, spots in per_detector.items()}
    results["union"] = score(errors, union)

    for kind in (WORD, LAYOUT):
        print(f"{kind} errors")
        for name, r in results.items():
            print(_row(name, r[kind]))
    pages = len(context.get("pages") or [])
    print("\ntime")
    for name, secs in seconds.items():
        per_page = f"   {secs / pages:6.2f} s per page" if pages else ""
        print(f"  {name:<14} {secs:7.2f} s{per_page}")
    print("\nmissed (union):")
    for e in results["union"]["missed"]:
        truth_note = f"   (truth: {e['truth']})" if e["truth"] else ""
        print(f"  {e['kind']:<6} {e['what']:<8} {snippet(ocr, e['start'], e['end'])}{truth_note}")
    print("\nfalse alarms (union):")
    for s in results["union"]["false_alarms"]:
        print(f"  {s['kind']:<6} {s['detector']:<12} {snippet(ocr, s['start'], s['end'])}   ({s['reason']})")
    print_regions(errors, union, [s for spots in per_detector.values() for s in spots])
    return 0


def print_regions(errors: List[Dict[str, Any]], union: List[Dict[str, Any]], raw: List[Dict[str, Any]]) -> None:
    """Each region's size and the errors it covers, and the errors that only a region finds, so a big
    region can't quietly buy recall."""
    print("\nregions (union):")
    for r in (s for s in union if is_region(s)):
        found = sum(1 for e in errors if e["kind"] == r["kind"] and hits(r, e))
        print(f"  {r['start']}-{r['end']}   {r['end'] - r['start']} chars   errors found {found}   ({r['reason']})")
    plain = combine([s for s in raw if not is_region(s)])
    found_union = [e for e in errors if any(hits(s, e) for s in union if s["kind"] == e["kind"])]
    only = [e for e in found_union if not any(hits(s, e) for s in plain if s["kind"] == e["kind"])]
    print(f"errors found only via regions: {len(only)}")
    for e in only:
        print(f"  {e['kind']:<6} {e['what']:<8} {' '.join((e['ocr'] or e['truth']).split())[:80]}")


if __name__ == "__main__":
    sys.exit(main())
