"""The one lock every use of pdfium holds, Echo's and Docling's alike.

pdfium is not thread-safe. Docling's pypdfium2 reader (used where Windows blocks docling-parse)
takes ``docling.utils.locks.pypdfium2_lock``, so that name must be this same lock, or Echo and
Docling could use pdfium at the same time. Re-entrant: Echo's helpers nest it.
"""
import sys
import threading

PDFIUM_LOCK = threading.RLock()


def share_pdfium_lock() -> None:
    """Makes Docling's pdfium lock, in every Docling module already loaded, the shared lock."""
    try:
        import docling.utils.locks as docling_locks
    except ImportError:
        return
    docling_locks.pypdfium2_lock = PDFIUM_LOCK
    for name, module in list(sys.modules.items()):
        if name.startswith("docling") and getattr(module, "pypdfium2_lock", None) is not None:
            module.pypdfium2_lock = PDFIUM_LOCK
