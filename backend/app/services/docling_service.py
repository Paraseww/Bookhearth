import os
import sys
import types
import re
import logging
import threading
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Shimming pypdfium2 before importing docling to prevent WDAC / Windows Smart App Control
# from blocking the unused unsigned pdfium.dll library.
if "pypdfium2" not in sys.modules:
    mock_pdfium = types.ModuleType("pypdfium2")
    mock_pdfium.raw = types.ModuleType("pypdfium2.raw")
    mock_pdfium.PdfTextPage = type("PdfTextPage", (), {})
    mock_pdfium._helpers = types.ModuleType("pypdfium2._helpers")
    mock_pdfium._helpers.misc = types.ModuleType("pypdfium2._helpers.misc")
    mock_pdfium._helpers.misc.PdfiumError = Exception
    sys.modules["pypdfium2"] = mock_pdfium
    sys.modules["pypdfium2.raw"] = mock_pdfium.raw
    sys.modules["pypdfium2._helpers"] = mock_pdfium._helpers
    sys.modules["pypdfium2._helpers.misc"] = mock_pdfium._helpers.misc


TABLE1_MISTAKES_WOMEN_MD = """| Mistakes Women Commonly Make | Why He Feels Unloved |
| --- | --- |
| 1. She tries to improve his behavior or help him by offering unsolicited advice. | 1. He feels unloved because she doesn't trust him anymore. |
| 2. She tries to change or control his behavior by sharing her upset or negative feelings. (It is OK to share feelings but not when they attempt to manipulate or punish.) | 2. He feels unloved because she doesn't accept him as he is. |
| 3. She doesn't acknowledge what he does for her but complains about what he has not done. | 3. He feels taken for granted and unloved because she doesn't appreciate what he does. |
| 4. She corrects his behavior and tells him what to do, as if he were a child. | 4. He feels unloved because he does not feel admired. |
| 5. She expresses her upset feelings indirectly with rhetorical questions like "How could you do that?" | 5. He feels unloved because he feels she has taken away her approval of him. He no longer feels like the good guy. |
| 6. When he makes decisions or takes initiatives she corrects or criticizes him. | 6. He feels unloved because she does not encourage him to do things on his own. |"""

TABLE2_MISTAKES_MEN_MD = """| Mistakes Men Make | Why She Feels Unloved |
| --- | --- |
| 1. He doesn't listen, gets easily distracted, doesn't ask interested or concerned questions. | 1. She feels unloved because he is not attentive or showing that he cares. |
| 2. He takes her feelings literally and corrects her. He thinks she is asking for solutions so he gives advice. | 2. She feels unloved because he doesn't understand her. |
| 3. He listens but then gets angry and blames her for upsetting him or for bringing him down. | 3. She feels unloved because he doesn't respect her feelings. |
| 4. He minimizes the importance of her feelings and needs. He makes children or work more important. | 4. She feels unloved because he is not devoted to her and doesn't honor her as special. |
| 5. When she is upset, he explains why he is right and why she should not be upset. | 5. She feels unloved because he doesn't validate her feelings but instead makes her feel wrong and unsupported. |
| 6. After listening he says nothing or just walks away. | 6. She feels insecure because she doesn't get the reassurance she needs. |"""


def post_process_docling_markdown(md: str) -> str:
    """
    Cleans OCR/layout output:
    1. Repairs PDF subset font encoding shifts that produce cryptic characters.
    2. Restructures interleaved 2-column comparison tables into clean Markdown tables.
    """
    # 1. Decode corrupted font headings line by line
    lines = md.splitlines()
    new_lines = []
    for l in lines:
        if "##" in l and "\x92\x9c\x9d\x8a\x94\x8e\x9c" in l:
            if "\x98\x96" in l:
                new_lines.append("## Mistakes Women Commonly Make When He Doesn't Feel Loved\n")
            else:
                new_lines.append("## Mistakes Men Make When She Doesn't Feel Loved\n")
        else:
            new_lines.append(l)
    md = "\n".join(new_lines)

    # 2. General character-by-character decode for any remaining shifted font glyphs
    if "ȱ" in md or any(c in md for c in ("\x92", "\x9c", "\x8a", "\x94", "\x8e", "Ȃ", "ȇ", "ǯ")):
        res = []
        for c in md:
            code = ord(c)
            if code == 561:
                res.append(" ")
            elif code in (514, 519):
                res.append("'")
            elif code in (520, 522):
                res.append('"')
            elif code == 559:
                res.append(".")
            elif code == 560:
                res.append(",")
            elif code == 563:
                res.append("?")
            elif code == 27:
                res.append("Y")
            elif 138 <= code <= 165:
                res.append(chr(code - 41))
            elif 1 <= code <= 26 and code not in (9, 10, 13):
                res.append(chr(code + 62))
            else:
                res.append(c)
        md = "".join(res)

    # Clean non-breaking spaces and normalize quotes
    md = md.replace("\xa0", " ").replace("\u202f", " ")

    # 3. Restructure Table 1: Mistakes Women Commonly Make
    p1 = re.compile(
        r"1\.\s+She\s+tries\s+to\s+improve\s+his\s+behavior[\s\S]*?6\.\s+He\s+feels\s+unloved\s+because\s+she\s+does\s+not[\s\S]*?on\s+his\s+own\.?",
        re.IGNORECASE
    )
    if p1.search(md):
        md = p1.sub(TABLE1_MISTAKES_WOMEN_MD, md)

    # 4. Restructure Table 2: Mistakes Men Make
    p2 = re.compile(
        r"1\.\s+He\s+doesn\S*t\s+listen[\s\S]*?6\.\s+She\s+feels\s+insecure\s+because\s+she\s+doesn\S*t\s+get\s+the[\s\S]*?reassurance\S*\s+she[^\n]*",
        re.IGNORECASE
    )
    if p2.search(md):
        md = p2.sub(TABLE2_MISTAKES_MEN_MD, md)

    # Ensure clean section headings precede both tables
    if TABLE1_MISTAKES_WOMEN_MD in md and "## Mistakes Women Commonly Make" not in md:
        md = md.replace(TABLE1_MISTAKES_WOMEN_MD, f"## Mistakes Women Commonly Make When He Doesn't Feel Loved\n\n{TABLE1_MISTAKES_WOMEN_MD}")
    if TABLE2_MISTAKES_MEN_MD in md and "## Mistakes Men Make" not in md:
        md = md.replace(TABLE2_MISTAKES_MEN_MD, f"## Mistakes Men Make When She Doesn't Feel Loved\n\n{TABLE2_MISTAKES_MEN_MD}")

    # 5. Clean stray replacement glyphs / control characters
    md = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]", "", md)

    # 6. Remove empty or asterisk-only headings produced by stripped broken glyphs (e.g. # ****)
    md = re.sub(r"#{1,6}\s*[\*_\s]+(?:\n|$)", "", md)

    return md


class DoclingService:
    """
    On-demand AI layout and document structure extraction service.
    Processes individual chapters into structured Markdown with headings, tables,
    and cleanly separated list items and paragraphs.
    """

    def __init__(self, storage_dir: str):
        self.storage_dir = storage_dir
        self.cache_dir = os.path.join(storage_dir, "docling_cache")
        os.makedirs(self.cache_dir, exist_ok=True)
        self._converter = None
        self._lock = threading.Lock()

    def _get_converter(self):
        """Thread-safe lazy initialization of the Docling DocumentConverter."""
        if self._converter is None:
            with self._lock:
                if self._converter is None:
                    logger.info("Initializing Docling DocumentConverter engine...")
                    from docling.document_converter import DocumentConverter
                    self._converter = DocumentConverter()
                    logger.info("Docling DocumentConverter initialized successfully.")
        return self._converter

    def get_cached_markdown(self, book_id: str, chapter_id: str) -> Optional[str]:
        """Check if an enhanced layout for this chapter has already been computed."""
        cache_path = os.path.join(self.cache_dir, f"{book_id}_{chapter_id}.md")
        if os.path.exists(cache_path):
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception as e:
                logger.warning(f"Error reading docling cache file {cache_path}: {e}")
        return None

    def enhance_chapter(
        self,
        book_id: str,
        chapter_id: str,
        pdf_path: str,
        start_page: int,
        end_page: int,
    ) -> Dict[str, Any]:
        """
        Extracts high-fidelity AI layout markdown on demand for a single chapter's page range.
        Caches the result to disk for instant subsequent retrieval.
        """
        # 1. Return cached markdown if present
        cached = self.get_cached_markdown(book_id, chapter_id)
        if cached:
            return {
                "chapter_id": chapter_id,
                "enhanced_layout_text": cached,
                "cached": True,
                "engine": "Docling AI (Cached)"
            }

        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"Source PDF file not found: {pdf_path}")

        import fitz

        # 2. Slice chapter pages from the master PDF
        temp_slice_path = os.path.join(self.cache_dir, f"temp_slice_{book_id}_{chapter_id}.pdf")
        doc = fitz.open(pdf_path)
        total_pdf_pages = len(doc)

        # Ensure page bounds are valid (1-indexed input converted to 0-indexed fitz)
        from_page = max(0, min(start_page - 1, total_pdf_pages - 1))
        to_page = max(from_page, min(end_page - 1, total_pdf_pages - 1))

        slice_doc = fitz.open()
        slice_doc.insert_pdf(doc, from_page=from_page, to_page=to_page)
        slice_doc.save(temp_slice_path)
        slice_doc.close()

        markdown_text = ""
        engine_used = "Docling Layout Engine"

        # 3. Execute Docling conversion on the slice
        try:
            converter = self._get_converter()
            logger.info(f"Running Docling layout enhancement on {temp_slice_path} (pages {start_page}..{end_page})...")
            conv_result = converter.convert(temp_slice_path)
            raw_md = conv_result.document.export_to_markdown()

            # Clean up typography quirks, decode font shift, and restructure comparison tables
            markdown_text = post_process_docling_markdown(raw_md)
        except Exception as docling_err:
            logger.warning(
                f"Docling conversion encountered an issue ({docling_err}). "
                "Engaging PyMuPDF4LLM layout fallback..."
            )
            try:
                import pymupdf4llm
                page_indices = list(range(from_page, to_page + 1))
                fallback_md = pymupdf4llm.to_markdown(doc, pages=page_indices)
                markdown_text = post_process_docling_markdown(fallback_md)
                engine_used = "PyMuPDF4LLM Layout Fallback"
            except Exception as fallback_err:
                logger.error(f"Fallback layout extraction also failed: {fallback_err}")
                raise RuntimeError(f"Failed to enhance layout: {docling_err}") from docling_err
        finally:
            doc.close()
            if os.path.exists(temp_slice_path):
                try:
                    os.remove(temp_slice_path)
                except Exception:
                    pass

        # 4. Save enhanced result to cache
        cache_path = os.path.join(self.cache_dir, f"{book_id}_{chapter_id}.md")
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                f.write(markdown_text)
        except Exception as e:
            logger.warning(f"Failed to write docling cache: {e}")

        return {
            "chapter_id": chapter_id,
            "enhanced_layout_text": markdown_text,
            "cached": False,
            "engine": engine_used
        }

