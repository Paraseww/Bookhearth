import pymupdf as fitz
import re
import uuid
import os
from typing import List, Dict, Any, Tuple, Optional
from app.models import Chapter, BookMetadata

class PDFService:
    def __init__(self, storage_dir: str = "storage"):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)

    def extract_book(self, file_path: str, original_filename: str) -> Tuple[BookMetadata, List[Chapter]]:
        """
        Parses a PDF file, extracts metadata, identifies chapter boundaries,
        and extracts the text for each chapter.
        """
        doc = fitz.open(file_path)
        book_id = str(uuid.uuid4())[:8]
        total_pages = doc.page_count

        # Default title is the clean filename; author & metadata are refined by Gemini LLM
        clean_name = os.path.splitext(original_filename)[0]
        title = clean_name.replace("-", " ").replace("_", " ").title()
        author = "Unknown"

        # Attempt extraction via Table of Contents (TOC / Outlines)
        toc = doc.get_toc() # format: [[lvl, title, page], ...]
        raw_sections = []

        if toc and len(toc) > 0:
            raw_sections = self._parse_toc(toc, total_pages)

        # Fallback 1: Heading pattern scan across pages if no valid TOC was found
        if not raw_sections:
            raw_sections = self._scan_for_chapter_headings(doc)

        # Fallback 2: Page chunking if still no sections found
        if not raw_sections:
            raw_sections = self._fallback_page_chunks(total_pages)

        # Now extract text for each identified section and build Chapter objects
        chapters: List[Chapter] = []
        for idx, sec in enumerate(raw_sections):
            start_p = sec["start_page"]
            end_p = sec["end_page"]
            
            # Extract text from page range (1-indexed to 0-indexed)
            chapter_text = self._extract_text_for_range(doc, start_p, end_p)
            ch_match = re.search(r'\bchapter\s+(\d+)\b', sec["title"], re.IGNORECASE)
            ch_num = int(ch_match.group(1)) if ch_match else None

            # Clean redundant chapter title from start of body text
            chapter_text = self.clean_leading_chapter_title(sec["title"], ch_num, chapter_text)
            word_count = len(chapter_text.split())
            chapter_images = self._extract_images_for_range(doc, start_p, end_p, book_id)
            
            # Average narration speed is ~150 words per minute
            est_minutes = round(word_count / 150.0, 1)
            preview = chapter_text[:250].strip() + ("..." if len(chapter_text) > 250 else "")

            chapter = Chapter(
                id=f"{book_id}_ch_{idx + 1}",
                index=idx + 1,
                chapter_number=ch_num,
                title=sec["title"],
                start_page=start_p,
                end_page=end_p,
                word_count=word_count,
                estimated_listening_minutes=est_minutes,
                preview_text=preview,
                text=chapter_text,
                images=chapter_images
            )
            chapters.append(chapter)

        # Count actual numbered chapters for the book badge
        numbered_chapters = [ch for ch in chapters if re.search(r'\bchapter\s+\d+\b', ch.title, re.I)]
        chapter_count = len(numbered_chapters) if numbered_chapters else len(chapters)

        book_meta = BookMetadata(
            book_id=book_id,
            filename=original_filename,
            title=title.strip(),
            author=author.strip(),
            total_pages=total_pages,
            total_chapters=chapter_count
        )

        doc.close()
        return book_meta, chapters

    def _parse_toc(self, toc: List[List[Any]], total_pages: int) -> List[Dict[str, Any]]:
        """
        Parses PyMuPDF TOC outline entries.
        Filters for top-level entries (level 1 or 2).
        """
        sections = []
        # Filter for major sections (level 1, or level 2 if few level 1 items exist)
        lvl1 = [entry for entry in toc if entry[0] == 1 and entry[2] > 0]
        entries = lvl1 if len(lvl1) >= 2 else [entry for entry in toc if entry[0] <= 2 and entry[2] > 0]

        if not entries:
            return []

        for i, entry in enumerate(entries):
            title = entry[1].strip()
            start_page = max(1, entry[2])
            
            # Next entry determines the end page
            if i + 1 < len(entries):
                next_start = entries[i + 1][2]
                end_page = max(start_page, next_start - 1)
            else:
                end_page = total_pages

            sections.append({
                "title": title,
                "start_page": start_page,
                "end_page": min(end_page, total_pages)
            })

        return sections

    @staticmethod
    def _decode_corrupted_char(c: str) -> str:
        code = ord(c)
        if code in (561, 0x0231):
            return ' '
        if code in (522, 0x020a):
            return '• '
        if code in (520, 0x0208, 515, 0x0203, 496, 0x01f0, 698, 0x02ba, 8243, 0x2033, 8246, 0x2036):
            return '"'
        if code in (514, 519, 0x0202, 0x0207, 697, 0x02b9, 8242, 0x2032, 8245, 0x2035):
            return "'"
        if code in (495, 558, 0x01ef, 0x022e):
            return '.'
        if code in (499, 0x01f3):
            return '...'
        if code in (501, 0x01f5, 529, 0x0211):
            return '?'
        if code in (531, 0x0213):
            return '!'
        if code in (530, 0x0212, 507, 0x01fb):
            return '-'
        if code in (527, 0x020f):
            return ';'
        if code in (526, 0x020e):
            return ':'
        # Uppercase: codes 3..28 -> A..Z (ASCII 65..90)
        if 3 <= code <= 28:
            return chr(code + 62)
        # Lowercase: codes 138..163 -> a..z (ASCII 97..122)
        if 138 <= code <= 163:
            return chr(code - 41)
        return c

    @classmethod
    def _is_corrupted_font_span(cls, text: str) -> bool:
        if '\u0231' in text:
            return True
        shifted = sum(1 for c in text if (138 <= ord(c) <= 159) or (3 <= ord(c) <= 28 and ord(c) not in (9, 10, 13)))
        return shifted >= 2

    @classmethod
    def _decode_corrupted_span(cls, text: str) -> str:
        return ''.join(cls._decode_corrupted_char(c) for c in text)

    @staticmethod
    def _is_subheading_line(text: str) -> bool:
        t = text.strip()
        if len(t) < 3 or len(t) > 130:
            return False
        if t.endswith(('.', '!', '?', ':', ';', ',')):
            return False
        if t.startswith(('"', "'", '[', '|')):
            return False
        # Letter closings/sign-offs (e.g. "Love, Samantha", "With love, Lesley")
        if re.match(r'^(?:Love|With love|Sincerely|Yours truly),\s+[A-Z]', t, re.I):
            return False
        # Explicit step headings (e.g. "Step 1: Motivation", "Step 2: Practice")
        if re.match(r'^Step\s+\d+:\s+[A-Za-z]', t, re.I):
            return True
        alpha = re.sub(r'[^a-zA-Z]', '', t)
        if len(alpha) >= 4 and alpha == alpha.upper():
            return True
        if re.match(r'^\d+\.\s+[A-Z]', t):
            words = t.split()[1:]
            if words and sum(1 for w in words if w and w[0].isupper()) >= len(words) * 0.45:
                return True
        words = t.split()
        if 2 <= len(words) <= 12:
            # Exclude short common English connectives / prepositions from capitalization requirement
            CONNECTIVES = {'a', 'an', 'the', 'and', 'but', 'or', 'for', 'nor', 'on', 'at', 'to', 'from', 'by', 'in', 'of', 'into', 'with', 'without'}
            content_words = [w for w in words if w.lower() not in CONNECTIVES]
            if content_words:
                cap_count = sum(1 for w in content_words if w and w[0].isupper())
                if cap_count >= len(content_words) * 0.7:
                    return True
            elif sum(1 for w in words if w and w[0].isupper()) >= len(words) * 0.55:
                return True
        return False

    def _extract_page_text(self, page: fitz.Page) -> str:
        """
        Extracts text from a page, automatically repairing shifted font encoding anomalies,
        detecting side-by-side multi-column comparison tables across blocks, and isolating section subheadings.
        """
        d = page.get_text('dict')
        raw_blocks = [b for b in d.get('blocks', []) if b.get('type') == 0]
        if not raw_blocks:
            return page.get_text("text")

        # Sort blocks by vertical reading position
        raw_blocks.sort(key=lambda b: b['bbox'][1])

        # Collect lines across blocks, filtering out bottom page numbers
        all_lines = []
        for b in raw_blocks:
            y_bot = b['bbox'][1]
            b_text = "".join("".join(s.get("text", "") for s in l.get("spans", [])) for l in b.get("lines", [])).strip()
            # Strip standalone footer page numbers
            if y_bot > 790 and b_text.isdigit():
                continue

            for line in b.get('lines', []):
                y0 = line['bbox'][1]
                x0 = line['bbox'][0]
                x1 = line['bbox'][2]
                line_parts = []
                for span in line.get('spans', []):
                    text = span.get('text', '')
                    if self._is_corrupted_font_span(text):
                        text = self._decode_corrupted_span(text)
                    line_parts.append(text)
                line_text = ''.join(line_parts).strip()
                if not line_text:
                    continue
                all_lines.append({
                    'y': y0,
                    'x0': x0,
                    'x1': x1,
                    'text': line_text
                })

        if not all_lines:
            return ""

        # Group lines by vertical Y position (within 3.5 points) to detect side-by-side columns
        rows = []
        for l in all_lines:
            y0 = l['y']
            matched_row = None
            for row in rows:
                if abs(row['y'] - y0) <= 3.5:
                    matched_row = row
                    break
            if matched_row:
                matched_row['cells'].append((l['x0'], l['x1'], l['text']))
            else:
                rows.append({'y': y0, 'cells': [(l['x0'], l['x1'], l['text'])]})

        rows.sort(key=lambda r: r['y'])

        # For each row, consolidate cells that are parts of the same column (gap < 16 pt)
        processed_rows = []
        for r in rows:
            sorted_cells = sorted(r['cells'], key=lambda c: c[0])
            merged_cells = []
            for c_x0, c_x1, c_text in sorted_cells:
                if not merged_cells:
                    merged_cells.append({'x0': c_x0, 'x1': c_x1, 'text': c_text})
                else:
                    prev_c = merged_cells[-1]
                    # If gap is very small (< 16 pt), it's part of the same cell/column
                    if (c_x0 - prev_c['x1']) < 16:
                        prev_c['text'] = f"{prev_c['text']} {c_text}".strip()
                        prev_c['x1'] = max(prev_c['x1'], c_x1)
                    else:
                        merged_cells.append({'x0': c_x0, 'x1': c_x1, 'text': c_text})
            processed_rows.append({'y': r['y'], 'cells': [(c['x0'], c['text']) for c in merged_cells]})

        # Calculate normal (median) line pitch to dynamically detect paragraph breaks by vertical distance
        pitches = []
        for i in range(1, len(processed_rows)):
            dy = processed_rows[i]['y'] - processed_rows[i-1]['y']
            if 8.0 <= dy <= 24.0:
                pitches.append(dy)
        normal_pitch = sorted(pitches)[len(pitches)//2] if pitches else 14.5

        # Group rows into chunks: table chunks vs text chunks
        chunks = []
        current_chunk = []
        current_type = None

        for r in processed_rows:
            cells = r['cells']
            is_multi = len(cells) > 1
            is_indented_single = len(cells) == 1 and cells[0][0] > 150

            if is_multi or (is_indented_single and current_type == 'table'):
                r_type = 'table'
            else:
                r_type = 'text'

            if r_type != current_type:
                if current_chunk:
                    chunks.append((current_type, current_chunk))
                current_chunk = [r]
                current_type = r_type
            else:
                current_chunk.append(r)

        if current_chunk:
            chunks.append((current_type, current_chunk))

        LIST_PREFIX_RE = re.compile(r'^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+')
        page_blocks = []
        for c_type, c_rows in chunks:
            if c_type == 'table':
                if any(len(r['cells']) > 1 for r in c_rows):
                    table_lines = []
                    prev_row_cells = None
                    for r in c_rows:
                        sorted_cells = sorted(r['cells'], key=lambda x: x[0])
                        # If single cell indented (wrapped cell in column 2/3), append to prev row
                        if len(sorted_cells) == 1 and sorted_cells[0][0] > 150 and table_lines and prev_row_cells and len(prev_row_cells) > 1:
                            wrapped_text = self._clean_string(sorted_cells[0][1])
                            prev_row_cells[-1] = f"{prev_row_cells[-1]} {wrapped_text}"
                            table_lines[-1] = "| " + " | ".join(prev_row_cells) + " |"
                        else:
                            prev_row_cells = [self._clean_string(c[1]) for c in sorted_cells]
                            table_lines.append("| " + " | ".join(prev_row_cells) + " |")
                    # If page_blocks already has a table at the end, fuse them!
                    if page_blocks and page_blocks[-1].startswith('|') and page_blocks[-1].endswith('|'):
                        page_blocks[-1] = f"{page_blocks[-1]}\n" + "\n".join(table_lines)
                    else:
                        page_blocks.append("\n".join(table_lines))
                else:
                    c_type = 'text'

            if c_type == 'text':
                current_group = []
                prev_row_y = None

                for r in c_rows:
                    row_y = r['y']
                    gap = (row_y - prev_row_y) if prev_row_y is not None else 0
                    prev_row_y = row_y

                    for cell in sorted(r['cells'], key=lambda x: x[0]):
                        clean_l = self._clean_string(cell[1])
                        # Check for run-in numbered headings (e.g. "4. Venusians Say Yes Even When the Score Is Uneven Men don't realize...")
                        run_in_m = re.match(r'^(\d+\.\s+[A-Z][a-zA-Z\s]{4,60}?(?:\.|\b))\s+([A-Z][a-z].+)$', clean_l)
                        if run_in_m:
                            potential_head = run_in_m.group(1).rstrip('.')
                            remainder_text = run_in_m.group(2)
                            if self._is_subheading_line(potential_head):
                                if current_group:
                                    page_blocks.append("\n".join(current_group))
                                    current_group = []
                                page_blocks.append(potential_head)
                                clean_l = remainder_text

                        is_gap_break = gap >= (1.35 * normal_pitch)
                        is_list_item = bool(LIST_PREFIX_RE.match(clean_l))

                        if self._is_subheading_line(clean_l):
                            if current_group:
                                page_blocks.append("\n".join(current_group))
                                current_group = []
                            # Fuse wrapped all-uppercase subheadings across adjacent lines
                            is_curr_upper = (
                                len(re.sub(r'[^a-zA-Z]', '', clean_l)) >= 3 and
                                re.sub(r'[^a-zA-Z]', '', clean_l).isupper() and
                                not re.match(r'^\d+\.', clean_l)
                            )
                            prev_b = page_blocks[-1] if page_blocks else ""
                            is_prev_upper = (
                                bool(prev_b) and
                                self._is_subheading_line(prev_b) and
                                len(re.sub(r'[^a-zA-Z]', '', prev_b)) >= 4 and
                                re.sub(r'[^a-zA-Z]', '', prev_b).isupper() and
                                not re.match(r'^\d+\.', prev_b) and
                                not prev_b.endswith(('.', '!', '?', ':', ';'))
                            )
                            # Also fuse wrapped title-case subheadings across adjacent lines
                            is_curr_title = not is_curr_upper and not clean_l.endswith(('.', '!', '?', ':', ';'))
                            is_prev_title = (
                                bool(prev_b) and
                                self._is_subheading_line(prev_b) and
                                not prev_b.replace(' ', '').isupper() and
                                not prev_b.endswith(('.', '!', '?', ':', ';')) and
                                not re.match(r'^\d+\.', prev_b)
                            )
                            if is_curr_upper and is_prev_upper:
                                if prev_b.endswith('-'):
                                    page_blocks[-1] = f"{prev_b[:-1]}{clean_l}"
                                else:
                                    page_blocks[-1] = f"{prev_b} {clean_l}"
                            elif is_curr_title and is_prev_title and (len(prev_b) + len(clean_l) < 110):
                                if prev_b.endswith('-'):
                                    page_blocks[-1] = f"{prev_b[:-1]}{clean_l}"
                                else:
                                    page_blocks[-1] = f"{prev_b} {clean_l}"
                            else:
                                page_blocks.append(clean_l)
                        else:
                            # If vertical gap indicates a new paragraph or if it's a list item, start a new block
                            if (is_gap_break or is_list_item) and current_group:
                                page_blocks.append("\n".join(current_group))
                                current_group = []
                            current_group.append(clean_l)
                if current_group:
                    page_blocks.append("\n".join(current_group))

        if not page_blocks:
            return page.get_text("text")
        return '\n\n'.join(page_blocks)

    LIGATURE_MAP = {
        '\ufb00': 'ff',
        '\ufb01': 'fi',
        '\ufb02': 'fl',
        '\ufb03': 'ffi',
        '\ufb04': 'ffl',
        '\ufb05': 'ft',
        '\ufb06': 'st',
        'œ': 'oe',
        'Œ': 'OE',
        'æ': 'ae',
        'Æ': 'AE',
    }

    def _clean_string(self, text: str) -> str:
        """
        Normalizes unicode hyphens, spaces, quotes, and ligatures to standard ASCII-friendly characters.
        Strips invisible zero-width characters and soft hyphens.
        """
        if not text:
            return ""

        # Decompose typographic ligatures
        for lig, repl in self.LIGATURE_MAP.items():
            if lig in text:
                text = text.replace(lig, repl)

        # Strip invisible non-printing characters & soft hyphens
        text = re.sub(r'[\xad\u200b\u200c\u200d\u200e\u200f\ufeff]', '', text)

        # Normalize unicode dashes & hyphens
        text = re.sub(r'[-\u2010\u2011\u2012\u2013\u2014\u2015\u2212]+', '-', text)
        # Normalize non-breaking and invisible whitespace to regular space
        text = re.sub(r'[\xa0\u202f\u0231]', ' ', text)
        # Normalize single quotes and apostrophes (including modifier letter prime \u02b9, \u0202, \u0207)
        text = re.sub(r'[\u2018\u2019\u201a\u201b\u02b9\u02bc\u02bd\u2032\u2035\u0202\u0207\u0060\u00b4\u0027]', "'", text)
        text = re.sub(r"'+", "'", text)
        # Normalize curly quotes, double primes, modifier letter double primes, and guillemets
        text = re.sub(r'[\u201c\u201d\u201e\u201f\u02ba\u2033\u2036\u00ab\u00bb\u0208\u0203\u01f0]', '"', text)
        text = re.sub(r'"+', '"', text)
        # Normalize period variants
        text = re.sub(r'[\u01ef\u022e]', '.', text)
        # Normalize replacement character (common PDF encoding glitch for dashes)
        text = text.replace('\ufffd', ' - ')
        # Collapse multiple horizontal spaces
        text = re.sub(r'[ \t]+', ' ', text)
        return text

    def clean_and_reflow_text(self, raw_text: str) -> str:
        """
        Cleans and reflows PDF text into natural paragraphs.
        Unwraps lines within paragraphs so speech flows smoothly without awkward line-end pauses,
        de-hyphenates broken words, fuses drop caps, and formats visual captions.
        """
        if not raw_text:
            return ""

        t = self._clean_string(raw_text)

        # De-hyphenate line wraps (e.g. 'differ-\nences' -> 'differences')
        t = re.sub(r'(\b[a-zA-Z]+)-\s*\n\s*([a-zA-Z]+\b)', r'\1\2', t)

        # Normalize line breaks
        t = t.replace('\r\n', '\n').replace('\r', '\n')

        # Drop-cap fusion: Connect isolated drop-cap letters to the beginning of the word
        # (e.g. "O  nce upon a time" -> "Once upon a time", "W hen Feelings" -> "When Feelings")
        # Excludes standalone words 'I' and 'A' unless followed by short grammatical fragments (e.g. 'I n' -> 'In')
        t = re.sub(r'(?m)^([B-HJ-Z])\s+([a-z]{2,}\b)', r'\1\2', t)
        t = re.sub(r'([.?!]\s+)([B-HJ-Z])\s+([a-z]{2,}\b)', r'\1\2\3', t)
        t = re.sub(r'(?m)^([IA])\s+([a-z]{1,2}\b)', r'\1\2', t)
        t = re.sub(r'([.?!]\s+)([IA])\s+([a-z]{1,2}\b)', r'\1\2\3', t)

        # Format visual captions into distinct editorial elements
        def _caption_repl(m):
            prefix = m.group(1).title()
            num = f" {m.group(2)}" if m.group(2) else ""
            desc = m.group(3).strip()
            return f"\n\n[{prefix}{num}: {desc}]\n\n"

        t = re.sub(
            r'(?m)^\s*(Figure|Fig\.|Illustration|Photo|Chart|Diagram|Table)\s*([0-9A-Za-z.\-]+)?[:.\-–—]\s*([^\n]+)$',
            _caption_repl,
            t,
            flags=re.IGNORECASE
        )

        # Split inlined list items that were flattened: e.g. "Sentence. 2. Next item"
        t = re.sub(r'([.?!]["\'”’]?)\s+(?=(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+[A-Z])', r'\1\n\n', t)

        # Split into potential paragraphs by double newline or blank lines
        raw_paras = re.split(r'\n\s*\n+', t)
        cleaned_paras = []
        LIST_RE = re.compile(r'^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+')

        for p in raw_paras:
            p_strip = p.strip()
            if not p_strip:
                continue

            # If it's a table block, preserve its internal newlines
            if any(line.strip().startswith('|') for line in p_strip.split('\n')):
                table_lines = [l.strip() for l in p_strip.split('\n') if l.strip()]
                cleaned_paras.append('\n'.join(table_lines))
                continue

            lines = [l.strip() for l in p_strip.split('\n') if l.strip()]
            if not lines:
                continue

            # Strip standalone page numbers (e.g. '11' on its own line/block)
            if len(lines) == 1 and lines[0].isdigit():
                continue
            if lines and lines[0].isdigit() and len(lines[0]) <= 4:
                lines = lines[1:]
            if lines and lines[-1].isdigit() and len(lines[-1]) <= 4:
                lines = lines[:-1]
            if not lines:
                continue

            # Un-wrap lines within normal paragraph, but preserve list boundaries so numbered items never merge
            curr_lines = []
            for line in lines:
                if LIST_RE.match(line) and curr_lines:
                    joined = ' '.join(curr_lines).strip()
                    joined = re.sub(r'[ \t]+', ' ', joined)
                    if joined:
                        cleaned_paras.append(joined)
                    curr_lines = [line]
                else:
                    curr_lines.append(line)
            if curr_lines:
                joined = ' '.join(curr_lines).strip()
                joined = re.sub(r'[ \t]+', ' ', joined)
                if joined:
                    cleaned_paras.append(joined)

        fused_paras = self._fuse_page_break_paragraphs(cleaned_paras)
        return '\n\n'.join(fused_paras)

    @classmethod
    def clean_leading_chapter_title(cls, title: str, ch_num: Optional[int], text: str) -> str:
        """
        Removes redundant chapter numbers and title headings that repeat at the start of chapter body text.
        Handles:
        - Multiline titles (e.g. 'Chapter 2 Mr. Fix-It and the' / 'Home-Improvement Committee')
        - Single-line titles (e.g. 'Chapter 1: The Cosmic Journey')
        - Prefixed section titles (e.g. 'Introduction Welcome to...', 'Acknowledgments I thank my wife...')
        - Standalone chapter indicators (e.g. 'Chapter 1')
        """
        if not text or not text.strip():
            return ""

        paras = [p.strip() for p in text.split('\n\n') if p.strip()]
        if not paras:
            return ""

        def norm(s: str) -> str:
            return re.sub(r'[^a-z0-9]', '', s.lower())

        title_norm = norm(title or '')
        # Extract subtitle if any (e.g. 'Chapter 2: Subtitle' -> 'Subtitle')
        sub_match = re.search(r'^(?:chapter\s+\d+|part\s+[ivx\d]+)\s*[:\-–—]\s*(.+)$', title or '', re.I)
        sub_title = sub_match.group(1).strip() if sub_match else (title or '')
        sub_norm = norm(sub_title)

        ch_label = f"chapter {ch_num}" if ch_num else ""
        ch_label_norm = norm(ch_label)

        # Target combinations representing valid titles
        target_combinations = {
            title_norm,
            sub_norm,
            ch_label_norm + sub_norm,
            ch_label_norm,
        }
        target_combinations = {t for t in target_combinations if t}

        # Step 1: Handle inline prefix on the first paragraph
        # e.g. "Acknowledgments I thank...", "Introduction Welcome to...", "Chapter 2: Echoes of the Stars Every..."
        first_p = paras[0]
        prefix_targets = [
            title,
            sub_title,
            ch_label,
            "Introduction",
            "Acknowledgments",
            "Acknowledgements",
            "Preface",
            "Prologue",
            "Epilogue",
            "Foreword",
            "Dedication",
            "Conclusion",
            "Afterword",
        ]
        prefix_targets = sorted({t for t in prefix_targets if t and len(t) >= 3}, key=len, reverse=True)

        for target in prefix_targets:
            pattern = r'^' + re.escape(target) + r'[\s:\-–—]+'
            m = re.match(pattern, first_p, re.IGNORECASE)
            if m:
                remainder = first_p[m.end():].strip()
                if remainder and (remainder[0].isupper() or remainder[0] in '"\'“”‘' or remainder[0].isdigit()):
                    paras[0] = remainder
                    first_p = remainder
                    break

        # Step 2: Handle leading paragraphs that match or piece together the title
        removed_count = 0
        accum_norm = ''

        for i in range(min(6, len(paras))):
            p = paras[i]
            p_norm = norm(p)
            if not p_norm:
                removed_count = i + 1
                continue

            # Skip standalone page numbers or "Page X"
            if re.match(r'^\d{1,4}$', p) or re.match(r'^page\s+\d+$', p, re.I):
                removed_count = i + 1
                continue

            new_accum = accum_norm + p_norm

            is_title_match = (
                new_accum in target_combinations or
                p_norm in target_combinations or
                bool(re.match(r'^chapter\d+$', p_norm)) or
                bool(re.match(r'^(part|section)\d+$', p_norm))
            )

            is_prefix = (
                any(t.startswith(new_accum) and len(new_accum) < len(t) for t in [title_norm, ch_label_norm + sub_norm, sub_norm]) and
                not re.search(r'[.?!]["\'”’]?$', p) and
                len(p) < 150
            )

            if is_title_match:
                removed_count = i + 1
                accum_norm = new_accum
                if new_accum in [title_norm, ch_label_norm + sub_norm, sub_norm]:
                    break # Entire title fully matched
            elif is_prefix:
                accum_norm = new_accum
                removed_count = i + 1
            else:
                break

        paras = paras[removed_count:]
        return '\n\n'.join(paras)

    @classmethod
    def _fuse_page_break_paragraphs(cls, paras: List[str]) -> List[str]:
        """
        Fuses paragraphs and sentences that were artificially severed across PDF page breaks.
        Re-attaches hyphenated split words, joins split table rows across pages,
        and preserves subheadings without merging them into body text.
        """
        if not paras:
            return []

        TERMINAL_PUNCTUATION = ('.', '!', '?', ':', '—', '–', '-', '...', '…')
        TERMINAL_QUOTE_SUFFIXES = ('."', '!"', '?"', ':"', '.\'', '!\'', '?"', '!"', '..."', '…"')

        fused: List[str] = []
        for p in paras:
            p_clean = p.strip()
            if not p_clean:
                continue

            if not fused:
                fused.append(p_clean)
                continue

            prev = fused[-1]

            is_prev_table = any(l.strip().startswith('|') for l in prev.split('\n'))
            is_curr_table = any(l.strip().startswith('|') for l in p_clean.split('\n'))

            # Table continuation across page boundary: merge them into one continuous table!
            if is_prev_table and is_curr_table:
                fused[-1] = f"{prev}\n{p_clean}"
                continue

            if is_prev_table or is_curr_table:
                fused.append(p_clean)
                continue

            is_prev_caption = prev.startswith('[') and prev.endswith(']')
            is_curr_caption = p_clean.startswith('[') and p_clean.endswith(']')
            is_prev_list = bool(re.match(r'^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+', prev))
            is_curr_list = bool(re.match(r'^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+', p_clean))
            if is_prev_list or is_curr_list:
                fused.append(p_clean)
                continue
            is_prev_subheading = cls._is_subheading_line(prev)
            is_curr_subheading = cls._is_subheading_line(p_clean)

            ends_with_terminal = (
                prev.endswith(TERMINAL_PUNCTUATION) or
                prev.endswith(TERMINAL_QUOTE_SUFFIXES) or
                prev.endswith('."') or prev.endswith('?"') or prev.endswith('!"') or
                prev.endswith('.\'') or prev.endswith('?\'') or prev.endswith('!\'')
            )

            starts_with_lower = p_clean[0].islower() if p_clean else False
            hyphen_match = re.search(r'(\b[a-zA-Z]+)-$', prev)

            # Multi-line all-uppercase subheadings fusion across visual line breaks / page breaks
            is_prev_all_upper = (
                is_prev_subheading and
                len(re.sub(r'[^a-zA-Z]', '', prev)) >= 4 and
                re.sub(r'[^a-zA-Z]', '', prev).isupper() and
                not re.match(r'^\d+\.', prev) and
                not ends_with_terminal
            )
            is_curr_all_upper = (
                is_curr_subheading and
                len(re.sub(r'[^a-zA-Z]', '', p_clean)) >= 3 and
                re.sub(r'[^a-zA-Z]', '', p_clean).isupper() and
                not re.match(r'^\d+\.', p_clean) and
                not p_clean.endswith(('.', '!', '?', ':', ';'))
            )

            # Also fuse wrapped title-case subheadings across adjacent lines
            is_prev_title = (
                is_prev_subheading and
                not prev.replace(' ', '').isupper() and
                not re.match(r'^\d+\.', prev) and
                not ends_with_terminal
            )
            is_curr_title = (
                is_curr_subheading and
                not p_clean.replace(' ', '').isupper() and
                not re.match(r'^\d+\.', p_clean) and
                not p_clean.endswith(('.', '!', '?', ':', ';'))
            )

            if (is_prev_all_upper and is_curr_all_upper) or (is_prev_title and is_curr_title and len(prev) + len(p_clean) < 110):
                if hyphen_match:
                    fused[-1] = f"{prev[:-1]}{p_clean}"
                else:
                    fused[-1] = f"{prev} {p_clean}"
                continue

            should_fuse = False
            if not is_prev_caption and not is_curr_caption and not is_curr_list and not is_prev_subheading and not is_curr_subheading:
                if hyphen_match:
                    fused[-1] = prev[:-1] + p_clean
                    continue
                elif starts_with_lower or not ends_with_terminal:
                    should_fuse = True

            if should_fuse:
                fused[-1] = f"{prev} {p_clean}"
            else:
                fused.append(p_clean)

        return fused

    def _scan_for_chapter_headings(self, doc: fitz.Document) -> List[Dict[str, Any]]:
        """
        Scans pages for common chapter heading patterns (Chapter 1, Introduction, etc.).
        Filters out Table of Contents pages and intelligently captures multi-line subtitles.
        """
        chapter_pattern = re.compile(
            r'^\s*(chapter\s+\d+|part\s+[ivx\d]+|introduction|prologue|epilogue|preface|foreword|acknowledgements|acknowledgments|dedication|conclusion|afterword|about the author)\b', 
            re.IGNORECASE
        )
        found_sections = []

        for page_num in range(doc.page_count):
            text = self._extract_page_text(doc[page_num])
            # Normalize whitespace, hyphens, and quotes
            text = self._clean_string(text)
            lines = [re.sub(r'\s+', ' ', l).strip() for l in text.split("\n") if l.strip()]
            
            if not lines:
                continue

            # 1. Skip Table of Contents / Contents pages
            is_toc_page = any(re.match(r'^(contents|table of contents)\b', l, re.I) for l in lines[:5])
            chapter_mentions = [l for l in lines if chapter_pattern.match(l)]
            if is_toc_page or len(chapter_mentions) >= 3:
                continue

            # 2. Inspect first 6 lines of the page for chapter heading
            for i, line in enumerate(lines[:6]):
                # Skip isolated page numbers (e.g. "1", "11", "24")
                if line.isdigit() and len(line) <= 4:
                    continue

                m = chapter_pattern.match(line)
                if m and len(line) < 100:
                    title = line

                    # Check for subtitles on subsequent lines (e.g., Chapter 1 \n Men Are from Mars \n Women Are from Venus)
                    subtitles = []
                    for j in range(i + 1, min(i + 4, len(lines))):
                        sub = lines[j]
                        if chapter_pattern.match(sub) or len(sub) > 65 or sub.endswith('.'):
                            break
                        subtitles.append(sub)

                    if subtitles:
                        sub_text = ' '.join(subtitles)
                        sub_text = re.sub(r'-\s+', '-', sub_text)
                        # If title doesn't already contain a colon, add it
                        if ':' not in title:
                            title = f"{title}: {sub_text}"
                        else:
                            title = f"{title} {sub_text}"

                    found_sections.append({
                        "title": title.strip(),
                        "start_page": page_num + 1
                    })
                    break

        if not found_sections:
            return []

        # Fix end pages
        sections = []
        for i, sec in enumerate(found_sections):
            start_p = sec["start_page"]
            if i + 1 < len(found_sections):
                end_p = max(start_p, found_sections[i + 1]["start_page"] - 1)
            else:
                end_p = doc.page_count
            sections.append({
                "title": sec["title"],
                "start_page": start_p,
                "end_page": end_p
            })

        return sections

    def _fallback_page_chunks(self, total_pages: int, chunk_size: int = 10) -> List[Dict[str, Any]]:
        """
        Divides the document into fixed page intervals when no headings or TOC exist.
        """
        sections = []
        part = 1
        for start in range(1, total_pages + 1, chunk_size):
            end = min(start + chunk_size - 1, total_pages)
            sections.append({
                "title": f"Section {part} (Pages {start}–{end})",
                "start_page": start,
                "end_page": end
            })
            part += 1
        return sections

    def _extract_text_for_range(self, doc: fitz.Document, start_page: int, end_page: int) -> str:
        """
        Extracts clean text across a page range (1-indexed).
        """
        extracted_text = []
        for p in range(start_page - 1, min(end_page, doc.page_count)):
            page_text = self._extract_page_text(doc[p])
            if page_text:
                extracted_text.append(page_text.strip())

        raw_joined = "\n\n".join(extracted_text)
        cleaned = self.clean_and_reflow_text(raw_joined)
        return cleaned.strip()

    def _extract_images_for_range(self, doc: fitz.Document, start_page: int, end_page: int, book_id: str) -> List[str]:
        """
        Extracts legitimate visual illustrations and diagrams from the page range,
        filtering out tiny tracking pixels or spacers.
        """
        images_dir = os.path.join(self.storage_dir, "images", book_id)
        os.makedirs(images_dir, exist_ok=True)
        extracted_urls = []
        seen_xrefs = set()

        for p in range(start_page - 1, min(end_page, doc.page_count)):
            try:
                page = doc[p]
                for img_idx, img_info in enumerate(page.get_images(full=True)):
                    xref = img_info[0]
                    if xref in seen_xrefs:
                        continue
                    seen_xrefs.add(xref)

                    base_img = doc.extract_image(xref)
                    w = base_img.get("width", 0)
                    h = base_img.get("height", 0)
                    # Filter out tiny tracking/spacer pixels (must be at least 45x45)
                    if w < 45 or h < 45:
                        continue

                    ext = base_img.get("ext", "png")
                    filename = f"p{p + 1}_img{img_idx}_{w}x{h}.{ext}"
                    file_path = os.path.join(images_dir, filename)
                    with open(file_path, "wb") as f_img:
                        f_img.write(base_img["image"])

                    extracted_urls.append(f"/api/storage/images/{book_id}/{filename}")
            except Exception:
                continue

        return extracted_urls
