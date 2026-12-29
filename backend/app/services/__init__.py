"""Service layer.

Importing any ``app.services`` module runs this file first, so what is below is
done exactly once, before docling is imported.
"""
import os
import sys


def leave_out_blocked_reader(platform, environ, modules) -> bool:
    """On Windows, docling-parse counts as not installed: True when it was left out.

    Windows Smart App Control blocks its native file and warns the reader each time a PDF is read.
    Docling works without it, and pypdfium2 reads the pages (see ``docling_service.pdf_reader_backend``).
    ``ECHO_PDF_READER=docling-parse`` keeps it.
    """
    if platform != "win32" or "docling_parse" in modules:
        return False
    if (environ.get("ECHO_PDF_READER") or "").strip().lower() == "docling-parse":
        return False
    modules["docling_parse"] = None  # any import of it now raises ImportError, without opening its files
    return True


leave_out_blocked_reader(sys.platform, os.environ, sys.modules)

# Docling and Echo must take the same pdfium lock (see pdfium_lock.py).
from app.services.pdfium_lock import share_pdfium_lock  # noqa: E402

share_pdfium_lock()
