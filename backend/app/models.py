from pydantic import BaseModel
from typing import List, Optional

class Chapter(BaseModel):
    id: str
    index: int
    title: str
    start_page: int
    end_page: int
    word_count: int
    estimated_listening_minutes: float
    preview_text: str
    text: Optional[str] = None

class BookMetadata(BaseModel):
    book_id: str
    filename: str
    title: str
    author: Optional[str] = "Unknown"
    total_pages: int
    total_chapters: int

class UploadResponse(BaseModel):
    success: bool
    book: BookMetadata
    chapters: List[Chapter]

