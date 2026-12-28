"""Tidy sections for an EPUB: what a free e-book (Project Gutenberg and others) puts around the story.

Nothing is lost: every word stays in the book, at its place. Only what counts as a chapter, and what is a chapter's
title, changes: a picture's caption inside a heading is not the title, title pages are front pages, and the
distributor's licence is a back page of its own instead of the end of the last chapter.
"""
import re
from typing import Dict, List

from bs4 import BeautifulSoup

from app.services.chapter_detector import (
    GUTENBERG_END, GUTENBERG_LICENCE_TITLE, KIND_BACK, KIND_CHAPTER, KIND_FRONT, TITLE_PAGE_TITLE, is_licence_title, is_title_page,
    named_heading_kind, norm_key,
)
from app.services.epub_markdown import HTML_BLOCK_SEP

HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_TAGS = re.compile(r"<[^>]+>")
_COMMENTS = re.compile(r"<!--.*?-->", re.S)


def _is_caption(tag) -> bool:
    return tag.name == "figcaption" or any("caption" in c.lower() for c in tag.get("class") or [])


def captions_out_of_headings(soup: BeautifulSoup) -> Dict[str, str]:
    """A caption (with its picture) standing inside a chapter heading moves to its own paragraph under it.
    Returns {the heading's old words as a key: its new words}: contents lists repeat the old ones."""
    renamed: Dict[str, str] = {}
    for heading in soup.find_all(HEADINGS):
        captions = [t for t in heading.find_all(_is_caption) if not any(_is_caption(p) for p in t.parents if p is not heading)]
        if not captions:
            continue
        old = heading.get_text(" ")
        rest = old
        for caption in captions:
            rest = rest.replace(caption.get_text(" "), " ", 1)
        if not norm_key(rest):
            continue  # the caption is the heading
        after = heading
        for piece in [*heading.find_all("img"), *captions]:
            if any(piece in c.descendants for c in captions):
                continue  # goes with its caption
            para = soup.new_tag("p")
            para.append(piece.extract())
            after.insert_after(para)
            after = para
        for edge in (list(heading.children), list(reversed(list(heading.children)))):
            for node in edge:  # line breaks that parted the caption from the title
                if getattr(node, "name", None) == "br" or not (node.get_text() if hasattr(node, "get_text") else str(node)).strip():
                    if getattr(node, "attrs", None):
                        continue  # an anchor links may point to
                    node.extract()
                else:
                    break
        renamed[norm_key(old)] = " ".join(heading.get_text(" ").split())
    return renamed


CAPTION_MAX_WORDS = 60


def mark_captions(soup: BeautifulSoup) -> None:
    """A picture's caption is set small and centred, so it never reads as a line of the story."""
    for caption in soup.find_all(_is_caption):
        if len(caption.get_text(" ").split()) > CAPTION_MAX_WORDS:
            continue  # a wrapper that only has "caption" in its name
        alone = caption.parent if caption.parent.name == "p" and caption.parent.get_text(strip=True) == caption.get_text(strip=True) else caption
        for tag in [alone, caption, *caption.find_all(["p", "div"])]:
            tag["data-echo-align"], tag["data-echo-size"] = "center", "sm"


def _block_text(block: str) -> str:
    return " ".join(_TAGS.sub(" ", _COMMENTS.sub(" ", block)).replace("#", " ").split())


def _cut(blocks: List[str]) -> int:
    return next((i for i, b in enumerate(blocks) if GUTENBERG_END.match(_block_text(b))), len(blocks))


def part_licence(sections: list, make) -> None:
    """The licence after "*** END OF THE PROJECT GUTENBERG EBOOK" becomes the book's last, back-matter section.
    ``make(title, markdown, html, files)`` builds a section."""
    for n in range(len(sections) - 1, -1, -1):
        section = sections[n]
        md, html = section.markdown.split("\n\n"), section.html.split(HTML_BLOCK_SEP)
        at, at_html = _cut(md), _cut(html)
        if at == len(md) or at_html == len(html):
            continue
        tail, tail_html = "\n\n".join(md[at:]), HTML_BLOCK_SEP.join(html[at_html:])
        if not any(_block_text(b) for b in md[:at]):
            section.kind = KIND_BACK  # nothing but the licence
            return
        following = sections[n + 1] if n + 1 < len(sections) else None
        section.markdown, section.html = "\n\n".join(md[:at]), HTML_BLOCK_SEP.join(html[:at_html])
        if following is not None and is_licence_title(following.title):
            following.markdown = f"{tail}\n\n{following.markdown}"
            following.html = HTML_BLOCK_SEP.join(p for p in (tail_html, following.html) if p)
            following.files = tuple(dict.fromkeys(section.files[-1:] + following.files))
        else:
            sections.insert(n + 1, make(GUTENBERG_LICENCE_TITLE, tail, tail_html, section.files[-1:]))
        return


def mark_title_pages(sections: list, book_title: str, author: str) -> None:
    """Title pages before the first real chapter are front pages, so they take no chapter number, and those standing
    next to each other (the notice, the title, the subtitle) are one "Title page"."""
    titles = {id(s) for s in sections[:1] if s.kind == KIND_FRONT and s.title == TITLE_PAGE_TITLE}
    chapters = [s for s in sections if s.kind == KIND_CHAPTER and named_heading_kind(s.title) is None]
    for section in chapters[:-1]:  # a book always keeps a chapter
        text = " ".join(_block_text(b) for b in section.markdown.split("\n\n"))
        if not is_title_page(section.title, text, book_title, author):
            break
        section.kind = KIND_FRONT
        titles.add(id(section))
    n = 0
    while n < len(sections):
        section = sections[n]
        if id(section) in titles:
            section.title = TITLE_PAGE_TITLE
            while n + 1 < len(sections) and id(sections[n + 1]) in titles:
                more = sections.pop(n + 1)
                section.markdown = f"{section.markdown}\n\n{more.markdown}"
                section.html = HTML_BLOCK_SEP.join(p for p in (section.html, more.html) if p)
                section.files = tuple(dict.fromkeys(section.files + more.files))
        n += 1
