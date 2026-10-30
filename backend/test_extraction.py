import os
import sys

# Ensure backend directory is in path
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

from app.services.pdf_service import PDFService

def test():
    service = PDFService(storage_dir="storage")
    sample_pdf = "storage/sample_book.pdf"
    
    if not os.path.exists(sample_pdf):
        print(f"Error: {sample_pdf} not found.")
        return

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")
    print("=" * 50)
    print("BOOK EXTRACTION RESULTS:")
    print(f"Title: {book_meta.title}")
    print(f"Author: {book_meta.author}")
    print(f"Total Pages: {book_meta.total_pages}")
    print(f"Total Chapters Found: {len(chapters)}")
    print("=" * 50)

    for ch in chapters:
        print(f"\n[Chapter {ch.index}] {ch.title}")
        print(f"  Pages: {ch.start_page} to {ch.end_page}")
        print(f"  Word count: {ch.word_count} words (~{ch.estimated_listening_minutes} mins)")
        print(f"  Sample text: {ch.preview_text[:100]}...")

    assert len(chapters) == 3, f"Expected 3 chapters, got {len(chapters)}"
    print("\n[SUCCESS] TEST PASSED: All 3 chapters extracted successfully!")

if __name__ == "__main__":
    test()
