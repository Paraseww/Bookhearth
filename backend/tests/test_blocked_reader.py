"""On Windows Echo never touches docling-parse: Smart App Control blocks its native file and shows the reader
a warning each time a PDF is read (user, 2026-12-29)."""
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import leave_out_blocked_reader


def test_windows_leaves_docling_parse_out():
    modules = {}
    assert leave_out_blocked_reader("win32", {}, modules) is True
    assert modules == {"docling_parse": None}


@pytest.mark.parametrize("platform, environ", [("linux", {}), ("win32", {"ECHO_PDF_READER": "docling-parse"})])
def test_elsewhere_and_when_asked_for_it_stays(platform, environ):
    modules = {}
    assert leave_out_blocked_reader(platform, environ, modules) is False
    assert modules == {}


def test_a_loaded_reader_is_left_alone():
    loaded = object()
    modules = {"docling_parse": loaded}
    assert leave_out_blocked_reader("win32", {}, modules) is False
    assert modules["docling_parse"] is loaded


def test_docling_reads_pdfs_without_opening_the_file():
    """The whole of Docling loads with it left out, and no file of docling-parse is imported."""
    code = """
import sys
from app.services import leave_out_blocked_reader
assert leave_out_blocked_reader("win32", {}, sys.modules)
from app.services.docling_service import pdf_reader_backend
from app.services.pdfium_reader import EchoPdfiumBackend
import docling.document_converter
assert pdf_reader_backend() is EchoPdfiumBackend
print([m for m in sys.modules if m.startswith("docling_parse") and sys.modules[m] is not None])
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=100,
                         cwd=Path(__file__).resolve().parents[1])
    assert out.returncode == 0, out.stderr[-800:]
    assert out.stdout.strip().endswith("[]")
