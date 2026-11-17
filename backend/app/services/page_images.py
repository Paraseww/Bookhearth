"""Renders single PDF pages to PNG, so front pages can be shown exactly as printed."""
import os
import tempfile

import pypdfium2

ALLOWED_WIDTHS = frozenset({800, 1200, 1600})
DEFAULT_WIDTH = 1200


def page_image_path(out_dir: str, book_id: str, page: int, width: int) -> str:
    return os.path.join(out_dir, f"{book_id}_{page}_{width}.png")


def render_page_png(pdf_path: str, page: int, width: int, out_dir: str, book_id: str) -> str:
    """Returns the cached PNG of a 1-based ``page``, rendering it only when missing.

    Raises ``ValueError`` for a page outside the document. Errors from a damaged
    PDF (``pypdfium2.PdfiumError``) are left to the caller.
    """
    target = page_image_path(out_dir, book_id, page, width)
    if os.path.isfile(target):
        return target

    doc = pypdfium2.PdfDocument(pdf_path)
    try:
        if not 1 <= page <= len(doc):
            raise ValueError(f"page {page} is outside 1..{len(doc)}")
        pdf_page = doc[page - 1]
        try:
            image = pdf_page.render(scale=width / pdf_page.get_width()).to_pil()
        finally:
            pdf_page.close()
    finally:
        doc.close()

    os.makedirs(out_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out_dir, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            image.save(f, "PNG")
        os.replace(tmp, target)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return target
