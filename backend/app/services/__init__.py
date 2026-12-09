"""Service layer.

Importing any ``app.services`` module runs this file first, so the Windows DLL
shim below is applied exactly once, before docling is imported.
"""
import os
import sys

# Ensure Windows C++ runtime DLLs in docling_parse are discoverable
if sys.platform == "win32":
    for _p in sys.path:
        _dp = os.path.join(_p, "docling_parse")
        if os.path.isdir(_dp):
            try:
                os.add_dll_directory(_dp)
            except Exception:
                pass
            os.environ["PATH"] = _dp + os.pathsep + os.environ.get("PATH", "")

# Docling and Echo must take the same pdfium lock (see pdfium_lock.py).
from app.services.pdfium_lock import share_pdfium_lock  # noqa: E402

share_pdfium_lock()
