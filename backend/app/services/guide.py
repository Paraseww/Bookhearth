"""The chapter guide: a short reference summary Claude makes from the real PDF.

Never from Echo's own extracted text (it may be wrong, which is what the summary check looks for).
Scanned pages (``text_layer.pages_needing_ocr``) are shown to Claude as small page pictures;
computer-made pages go as the PDF's own stored text, read raw with pdfium. The helper for old-OCR
text under a page-sized picture (``page_images.ocr_derived_pages``) does not exist yet, so only
scanned pages count as picture pages.

Sidecar ``<book>_<chapter>.guide.json``:
``{version, rules_version, page_range, source, summary, names, terms, characters, previous, usage}``.
``characters`` (``[{"name", "gender"}]``) comes from the same call as the summary (no call of its own); casting
uses it to give each character a voice of the right gender from their first line.
A chapter longer than ``MAX_PICTURES`` pages is summarised in parts and joined by one short text call; the parts'
characters are merged here, in code.
"""
import hashlib
import io
import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

GUIDE_VERSION = 1
MAX_PICTURES = 20  # pages per Claude call
GUIDE_PART_WORDS = 3000  # words per Claude call for an EPUB chapter
PICTURE_WIDTH = 800
PICTURE_QUALITY = 70
PREVIOUS_CHARS = 240

Make = Callable[..., Tuple[Dict[str, Any], Dict[str, Any]]]


def guide_path(cache_dir: str, book_id: str, chapter_id: str) -> str:
    return os.path.join(cache_dir, f"{book_id}_{chapter_id}.guide.json")


def read_guide(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("summary"), str) else None


def is_current(guide: Optional[Dict[str, Any]], rules: Optional[str], pages: List[int]) -> bool:
    return (bool(guide) and guide.get("version") == GUIDE_VERSION and guide.get("rules_version") == (rules or "")
            and guide.get("page_range") == ([min(pages), max(pages)] if pages else []))


def guide_hash(guide: Optional[Dict[str, Any]]) -> Optional[str]:
    """What the summary check read: changes when the summary, names or terms change."""
    if not guide:
        return None
    body = json.dumps([guide.get("summary"), guide.get("names"), guide.get("terms")], sort_keys=True)
    return hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]


def one_line(guide: Optional[Dict[str, Any]]) -> Optional[str]:
    """The first sentence of a guide's summary (at most ``PREVIOUS_CHARS`` characters), or None."""
    if not guide or not guide.get("summary"):
        return None
    first = re.split(r"[.!?](?:\s|$)", guide["summary"].strip(), maxsplit=1)[0].strip()
    return first[:PREVIOUS_CHARS] if first else None


def jpeg_picture(image) -> bytes:
    """A page picture as Claude gets it: about ``PICTURE_WIDTH`` px wide, grayscale, JPEG."""
    image = image.convert("L")
    if image.width > PICTURE_WIDTH:
        image = image.resize((PICTURE_WIDTH, max(1, round(image.height * PICTURE_WIDTH / image.width))))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=PICTURE_QUALITY)
    return out.getvalue()


def raw_page_text(pdf_path: str, pages: List[int]) -> Dict[int, str]:
    """The text the PDF itself stores for each page (pdfium, no cleaning)."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    out: Dict[int, str] = {}
    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            for number in pages:
                page = pdf[number - 1]
                try:
                    textpage = page.get_textpage()
                    try:
                        out[number] = textpage.get_text_range()
                    finally:
                        textpage.close()
                finally:
                    page.close()
        finally:
            pdf.close()
    return out


def _runs(pages: List[int], scanned: set) -> List[Tuple[bool, List[int]]]:
    """Consecutive pages of the same kind, each run cut to at most ``MAX_PICTURES`` pages."""
    runs: List[Tuple[bool, List[int]]] = []
    for p in pages:
        picture = p in scanned
        if runs and runs[-1][0] == picture and len(runs[-1][1]) < MAX_PICTURES:
            runs[-1][1].append(p)
        else:
            runs.append((picture, [p]))
    return runs


def build_guide(pdf_path: str, pages: List[int], title: str, scanned: List[int], make: Make, join: Make,
                add_usage: Callable[[Dict[str, Any], Optional[Dict[str, Any]]], Dict[str, Any]]
                ) -> Dict[str, Any]:
    """``{source, summary, names, terms, usage}`` for the chapter's pages."""
    from app.services.finding.page_pictures import page_pictures

    scan = set(scanned) & set(pages)
    usage: Dict[str, Any] = {}
    parts: List[Dict[str, Any]] = []
    for picture, run in _runs(pages, scan):
        if picture:
            shots = [jpeg_picture(img) for _, img, _ in page_pictures(pdf_path, run)]
            part, used = make(title, run, pictures=shots)
        else:
            text = "\n\n".join(f"[page {n}]\n{t}" for n, t in raw_page_text(pdf_path, run).items())
            part, used = make(title, run, text=text)
        add_usage(usage, used)
        parts.append(part)
    if len(parts) == 1:
        result = parts[0]
    else:
        result, used = join(title, parts)
        add_usage(usage, used)
        result = {**result, "characters": merge_characters(parts)}
    source = "pictures" if scan == set(pages) else "mixed" if scan else "text"
    return {"source": source, **result, "usage": usage}


def merge_characters(parts: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """The parts' characters, each once (names match whatever their capitals), in order of first mention; a
    gender a later part knows fills an "unknown"."""
    out: Dict[str, Dict[str, str]] = {}
    for part in parts:
        for c in part.get("characters") or []:
            key = " ".join(c["name"].lower().split())
            if key not in out:
                out[key] = dict(c)
            elif out[key]["gender"] == "unknown":
                out[key]["gender"] = c["gender"]
    return list(out.values())


def split_parts(text: str, max_words: int = GUIDE_PART_WORDS) -> List[str]:
    """The text cut on blank lines into parts of at most ``max_words`` words (one paragraph longer
    than that is cut by words)."""
    parts: List[List[str]] = []
    count = 0
    for paragraph in re.split(r"\n\s*\n", text):
        words = paragraph.split()
        if not words:
            continue
        for i in range(0, len(words), max_words):
            piece = words[i:i + max_words]
            if not parts or count + len(piece) > max_words:
                parts.append([])
                count = 0
            parts[-1].append(" ".join(piece))
            count += len(piece)
    return ["\n\n".join(p) for p in parts]


def build_guide_from_text(text: str, title: str, pages: List[int], make: Make, join: Make,
                          add_usage: Callable[[Dict[str, Any], Optional[Dict[str, Any]]], Dict[str, Any]]
                          ) -> Dict[str, Any]:
    """Like ``build_guide`` for an EPUB chapter: Claude reads the chapter's own text, in parts."""
    usage: Dict[str, Any] = {}
    parts: List[Dict[str, Any]] = []
    chunks = split_parts(text) or [""]
    for number, part in enumerate(chunks, 1):
        made, used = make(title, pages, text=part, source="book", part=(number, len(chunks)))
        add_usage(usage, used)
        parts.append(made)
    if len(parts) == 1:
        result = parts[0]
    else:
        result, used = join(title, parts)
        add_usage(usage, used)
        result = {**result, "characters": merge_characters(parts)}
    return {"source": "text", **result, "usage": usage}


def write_guide(path: str, rules: Optional[str], pages: List[int], previous: Optional[str],
                built: Dict[str, Any]) -> None:
    tmp = f"{path}.tmp"
    data = {"version": GUIDE_VERSION, "rules_version": rules or "",
            "page_range": [min(pages), max(pages)] if pages else [], **built, "previous": previous}
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)
