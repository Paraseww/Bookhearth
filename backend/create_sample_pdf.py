import os
import pymupdf as fitz

def make_sample_pdf(output_path="storage/sample_book.pdf"):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    doc = fitz.open()

    # Page 1: Intro
    p1 = doc.new_page()
    p1.insert_text((50, 72), "Introduction", fontsize=24)
    p1.insert_text((50, 120), (
        "Welcome to The Art of Time and Space. This book explores how modern astrophysics "
        "and human imagination intertwine. Throughout these chapters, you will discover the mysteries "
        "of the universe, from the quantum fluctuations of the early cosmos to the colossal dances of distant galaxies."
    ), fontsize=12)

    # Page 2: Chapter 1
    p2 = doc.new_page()
    p2.insert_text((50, 72), "Chapter 1: The Cosmic Journey", fontsize=24)
    p2.insert_text((50, 120), (
        "Space is vast. You may think it is a long way down the road to the chemist, but that's just "
        "peanuts to space. When we gaze into the nocturnal sky, we are looking backward in time. "
        "Light travels at approximately 300,000 kilometers per second, meaning that the photons entering "
        "our eyes have completed journeys that began millions or billions of years ago."
    ), fontsize=12)

    # Page 3: Chapter 2
    p3 = doc.new_page()
    p3.insert_text((50, 72), "Chapter 2: Echoes of the Stars", fontsize=24)
    p3.insert_text((50, 120), (
        "Every heavy element in our bodies—the iron in our blood, the calcium in our bones, "
        "and the carbon in our DNA—was forged inside the nuclear furnaces of dying stars. "
        "We are not merely in the universe; the universe is within us. As Carl Sagan famously noted, "
        "we are a way for the cosmos to know itself."
    ), fontsize=12)

    # Add Table of Contents / Bookmarks
    # toc format: [lvl, title, page_number (1-indexed)]
    toc = [
        [1, "Introduction", 1],
        [1, "Chapter 1: The Cosmic Journey", 2],
        [1, "Chapter 2: Echoes of the Stars", 3]
    ]
    doc.set_toc(toc)
    doc.set_metadata({
        "title": "The Art of Time and Space",
        "author": "Dr. Sarah Mitchell"
    })

    doc.save(output_path)
    doc.close()
    print(f"Created sample PDF at: {output_path}")

if __name__ == "__main__":
    make_sample_pdf()
