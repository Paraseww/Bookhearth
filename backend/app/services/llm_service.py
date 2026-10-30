import os
import re
import json
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

# Load .env file
load_dotenv()

class LLMService:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
        self.model_name = "gemini-1.5-flash"
        self._init_client()

    def _init_client(self):
        self.client = None
        if self.api_key and len(self.api_key.strip()) > 5:
            try:
                from google import genai
                self.client = genai.Client(api_key=self.api_key.strip())
            except Exception as e:
                print(f"[LLMService] Failed to initialize Gemini Client: {e}")
                self.client = None

    def is_configured(self) -> bool:
        """Returns True if a valid Gemini API key is configured."""
        return self.client is not None and bool(self.api_key)

    def set_api_key(self, api_key: str):
        """Allows dynamically updating or setting the API key."""
        self.api_key = api_key.strip()
        self._init_client()

    def refine_book_metadata(self, cover_text: str, default_title: str = "Unknown", default_author: str = "Unknown") -> Dict[str, Any]:
        """
        Pillar 1: Metadata Detective
        Analyzes cover and front matter text to determine Title, Subtitle, Author, and Genre.
        """
        if not self.is_configured():
            return {
                "title": default_title,
                "subtitle": "",
                "author": default_author,
                "genre": "General",
                "ai_enhanced": False
            }

        prompt = f"""You are an expert library cataloger and document analyst.
Inspect the following text extracted from the first pages (cover, title page, and copyright) of a book:
---
{cover_text[:3000]}
---

Extract the following information in valid JSON format:
{{
  "title": "Exact Main Book Title",
  "subtitle": "Subtitle if present (or empty string)",
  "author": "Real Author Name(s) with credentials like Ph.D. if mentioned (e.g. John Gray, Ph.D.)",
  "genre": "Estimated Book Genre (e.g. Relationships & Self-Help, Fiction, Science, Business)",
  "one_sentence_description": "A punchy 1-sentence summary of what this book is about."
}}
Output ONLY the raw JSON object. Do not include markdown code fences or conversational text."""

        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt
            )
            raw_text = response.text.strip()
            # Clean markdown fences if present
            raw_text = re.sub(r'^```json\s*', '', raw_text)
            raw_text = re.sub(r'\s*```$', '', raw_text)
            data = json.loads(raw_text)
            data["ai_enhanced"] = True
            return data
        except Exception as e:
            print(f"[LLMService] Metadata refinement error: {e}")
            return {
                "title": default_title,
                "subtitle": "",
                "author": default_author,
                "genre": "General",
                "ai_enhanced": False,
                "error": str(e)
            }

    def clean_audio_script(self, chapter_text: str, chapter_title: str = "") -> Dict[str, Any]:
        """
        Pillar 2: Audio Script Doctor
        Rewrites print chapter text into a 100% faithful, spoken-word audiobook script.
        """
        if not self.is_configured():
            # Graceful fallback: clean citations and hyphens via regex
            return {
                "clean_script": self._heuristic_script_clean(chapter_text),
                "ai_enhanced": False,
                "message": "Processed with rule-based cleaner. Add Gemini API key for human-grade narration rewriting."
            }

        prompt = f"""You are an expert audiobook narration director.
Rewrite the following book chapter into a natural spoken-word narration script for a professional voice actor:
---
CHAPTER TITLE: {chapter_title}
RAW CHAPTER TEXT:
{chapter_text[:25000]}
---

STRICT NARRATION RULES:
1. FAITHFULNESS: Retain 100% of the author's narrative, words, dialogue, and ideas. DO NOT summarize, condense, or omit paragraphs.
2. AUDIO DE-NOISING: Strip out citation markers (e.g., [1], [14-16], (Smith et al., 2021)), footnotes, orphan page numbers, and running headers.
3. SPOKEN PRONUNCIATION: Disambiguate abbreviations based on context (e.g., 'St. Jude' -> 'Saint Jude', 'Baker St.' -> 'Baker Street', 'No.' -> 'Number').
4. LISTS & BULLETS: Convert numbered lists and bullets into smooth conversational speech (e.g., '1.' -> 'First:', '2.' -> 'Second:').
5. HYPHENS: Fix words awkwardly broken by line wraps.
6. OUTPUT: Return ONLY the cleaned narration script text. No meta commentary or intro."""

        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt
            )
            return {
                "clean_script": response.text.strip(),
                "ai_enhanced": True
            }
        except Exception as e:
            print(f"[LLMService] Script Doctor error: {e}")
            return {
                "clean_script": self._heuristic_script_clean(chapter_text),
                "ai_enhanced": False,
                "error": str(e)
            }

    def summarize_chapter(self, chapter_title: str, chapter_text: str) -> Dict[str, Any]:
        """
        Pillar 4: Study Companion
        Generates a 2-minute executive summary and 3-5 high-yield key takeaways.
        """
        if not self.is_configured():
            return {
                "summary": "AI summary requires a Gemini API key.",
                "takeaways": [],
                "ai_enhanced": False
            }

        prompt = f"""You are a master study coach.
Analyze the following book chapter and provide an executive summary and high-yield takeaways:
---
CHAPTER: {chapter_title}
TEXT:
{chapter_text[:25000]}
---

Return a valid JSON object with this exact structure:
{{
  "quick_summary": "A clear, engaging 2-to-3 paragraph summary explaining the key ideas in this chapter (suitable to be read aloud in 2 minutes).",
  "key_takeaways": [
    "First crucial insight or lesson",
    "Second crucial insight or lesson",
    "Third crucial insight or lesson"
  ],
  "discussion_question": "One thought-provoking question to test comprehension or spark self-reflection."
}}
Output ONLY raw JSON."""

        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt
            )
            raw = response.text.strip()
            raw = re.sub(r'^```json\s*', '', raw)
            raw = re.sub(r'\s*```$', '', raw)
            data = json.loads(raw)
            data["ai_enhanced"] = True
            return data
        except Exception as e:
            print(f"[LLMService] Summarize error: {e}")
            return {
                "summary": "Failed to generate summary.",
                "takeaways": [],
                "ai_enhanced": False,
                "error": str(e)
            }

    def cast_dialogue_segments(self, chapter_text: str) -> Dict[str, Any]:
        """
        Pillar 3: Casting Director (Cinematic Multi-Voice Story Mode)
        Splits text into speaker-tagged dialogue turns (narrator, character A, character B) with gender.
        """
        if not self.is_configured():
            return {
                "segments": [{"speaker": "narrator", "gender": "neutral", "text": chapter_text}],
                "characters": [],
                "ai_enhanced": False
            }

        prompt = f"""You are an audio drama casting director.
Analyze the following story excerpt and segment it into narration vs character dialogues:
---
TEXT:
{chapter_text[:12000]}
---

Return a valid JSON object:
{{
  "characters": [
    {{ "name": "character_name_lowercase", "gender": "male" or "female" }}
  ],
  "segments": [
    {{ "speaker": "narrator", "text": "narrative description text" }},
    {{ "speaker": "character_name", "gender": "male" or "female", "text": "spoken dialogue" }}
  ]
}}
STRICT RULES:
- Every piece of text must be preserved in exact sequential order.
- 'speaker' must be 'narrator' for scenic text or the specific character name for spoken quotes.
- Output ONLY raw JSON."""

        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt
            )
            raw = response.text.strip()
            raw = re.sub(r'^```json\s*', '', raw)
            raw = re.sub(r'\s*```$', '', raw)
            data = json.loads(raw)
            data["ai_enhanced"] = True
            return data
        except Exception as e:
            print(f"[LLMService] Casting error: {e}")
            return {
                "segments": [{"speaker": "narrator", "gender": "neutral", "text": chapter_text}],
                "characters": [],
                "ai_enhanced": False,
                "error": str(e)
            }

    def _heuristic_script_clean(self, text: str) -> str:
        """Rule-based text cleaner for when LLM API key is not configured."""
        # Strip citation brackets like [1], [12, 13]
        text = re.sub(r'\[\s*\d+(?:\s*,\s*\d+)*\s*\]', '', text)
        # Clean URLs
        text = re.sub(r'https?://\S+', 'link in text', text)
        # Clean bullet lists
        text = re.sub(r'(?m)^\s*[\•\*\–\—]\s*', '• ', text)
        # Clean excessive linebreaks
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

