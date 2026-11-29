import logging
from typing import List, Dict, Any, Optional
from app.services.llm_service import UniversalAIGateway, _safe_json_parse

logger = logging.getLogger("structure_agent")

# Evidence budgets. The page samples must cover the whole book: with the old
# 3,000-character cap the model only saw about the first 20 pages and had to
# guess where every later chapter started.
PAGE_SAMPLE_CHARS = 110
SAMPLE_EVIDENCE_CHARS = 60_000
FRONT_EVIDENCE_CHARS = 12_000


class DocumentStructureAgent:
    """
    Intelligent Document Structure & TOC Inspector Agent.
    Replaces rigid regex heuristic parsers with LLM-guided cognitive structure extraction:
    - Recognizes creative chapter titles without the word 'Chapter' (e.g. 'The Boy Who Lived', 'Prologue', 'Act I').
    - Discovers physical page offsets between printed TOC numbers and actual PDF pages.
    - Accurately establishes start_page and end_page boundaries across the document.
    """

    def __init__(self, llm_gateway: Optional[UniversalAIGateway] = None):
        # The uploader's own gateway; None = no AI (never a shared fallback gateway).
        self.llm = llm_gateway

    def is_available(self) -> bool:
        """True when a gateway was given and it is connected."""
        return self.llm is not None and self.llm.is_configured()

    def inspect_and_extract_chapters(
        self,
        front_pages: List[Dict[str, Any]],
        page_samples: List[Dict[str, Any]],
        total_pages: int,
        filename: str = ""
    ) -> List[Dict[str, Any]]:
        """
        Cognitive reasoning agent that analyzes front-matter and document samples
        to establish verified, continuous chapter boundaries.
        """
        if not self.is_available():
            logger.info("Universal AI Gateway not configured. Document Structure Agent skipped.")
            return []

        # Format front-matter evidence (TOC, title, introductory pages)
        front_evidence = "\n\n".join(
            f"--- [Physical PDF Page {item['page']}] ---\n{item['text'][:1200]}"
            for item in front_pages if item.get('text')
        )

        # Format physical page sample evidence (candidate page headers across the book)
        sample_evidence = "\n".join(
            f"Page {s['page']}: {s['sample'][:PAGE_SAMPLE_CHARS]}"
            for s in page_samples if s.get('sample')
        )

        sys_prompt = (
            "You are an expert Document Structure and Audiobook TOC Inspector Agent. "
            "Your job is to identify the true navigable chapters of a book or document "
            "and map them accurately to their PHYSICAL PDF PAGE numbers. "
            "Return ONLY a valid JSON array of chapter objects."
        )

        user_prompt = f"""DOCUMENT OVERVIEW:
- Total PDF Physical Pages: {total_pages}
- Document Name: {filename}

EVIDENCE 1: Front-Matter Pages (Title, Printed Table of Contents, Preface):
===
{front_evidence[:FRONT_EVIDENCE_CHARS]}
===

EVIDENCE 2: Physical Page Header Samples across the PDF:
===
{sample_evidence[:SAMPLE_EVIDENCE_CHARS]}
===

AGENT INSTRUCTIONS & RULES:
1. DETECT CREATIVE CHAPTER TITLES: Books often do NOT use the word 'Chapter'. They use creative titles (e.g., 'The Boy Who Lived', 'Prologue', 'Act I', 'The Departure'), or simply numbers ('1', '2', 'I', 'II'). Extract all such true narrative sections.
2. RESOLVE PHYSICAL PAGE OFFSET: Printed TOC pages often say Chapter 1 is on 'Page 1', but in the physical PDF that page is actually page 10, 12, or 15 due to front matter. Compare the printed TOC with Evidence 2 to determine the true PHYSICAL PDF page number where each chapter starts.
3. ESTABLISH EXACT BOUNDARIES:
   - Each section's 'start_page' must be its true physical PDF page.
   - 'end_page' of Chapter i must be (start_page of Chapter i+1) - 1.
   - The final chapter's 'end_page' must be {total_pages} (or right before index/bibliography).
4. FILTER OUT NOISE: Exclude pure publisher copyright pages, running page headers, and blank pages. Keep Prologue, Introduction, and Foreword if they contain substantive text.
5. NON-OVERLAPPING & CONTIGUOUS: Output must cover the document smoothly without overlapping page ranges.

Return ONLY a JSON array with this exact structure:
[
  {{"title": "Prologue: Before the Storm", "start_page": 5, "end_page": 11}},
  {{"title": "The Boy Who Lived", "start_page": 12, "end_page": 28}},
  {{"title": "The Vanishing Glass", "start_page": 29, "end_page": 44}}
]
"""

        try:
            pid = self.llm.active_provider_id
            routed_model = self.llm.resolve_model_for_task("structure_detection", pid)
            logger.info(f"[Structure Agent] Dispatching document structure analysis to {pid} ({routed_model})...")
            raw = self.llm._dispatch_completion(
                provider_id=pid,
                model=routed_model,
                api_key=self.llm.get_api_key(pid),
                base_url=self.llm.active_base_url,
                system_prompt=sys_prompt,
                user_prompt=user_prompt,
                json_mode=True
            )
            parsed = _safe_json_parse(raw)
            if isinstance(parsed, dict) and "chapters" in parsed:
                parsed = parsed["chapters"]

            if isinstance(parsed, list) and len(parsed) >= 2:
                validated = []
                for idx, item in enumerate(parsed):
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("title", f"Chapter {idx + 1}")).strip()
                    try:
                        sp = max(1, min(int(item.get("start_page", 1)), total_pages))
                        ep = max(sp, min(int(item.get("end_page", sp)), total_pages))
                    except (ValueError, TypeError):
                        sp = 1
                        ep = total_pages
                    validated.append({
                        "title": title,
                        "start_page": sp,
                        "end_page": ep
                    })

                if len(validated) >= 2:
                    # Sort by start_page
                    validated.sort(key=lambda x: x["start_page"])
                    
                    # Ensure non-overlapping continuity
                    for i in range(len(validated) - 1):
                        if validated[i]["end_page"] >= validated[i + 1]["start_page"]:
                            validated[i]["end_page"] = max(validated[i]["start_page"], validated[i + 1]["start_page"] - 1)
                    validated[-1]["end_page"] = max(validated[-1]["start_page"], total_pages)

                    logger.info(f"[Structure Agent] Successfully verified {len(validated)} chapters with exact physical boundaries.")
                    return validated
        except Exception as e:
            logger.warning(f"[Structure Agent] Cognitive chapter extraction failed: {e}")

        return []

