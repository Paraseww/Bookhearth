"""Only the chapter's own text goes to the AI for a summary (user, 2026-12-26)."""
from app.services.summary_store import text_to_summarize

MARK = "<!-- echo:formula befc7ac4bb55f27f_formula_0123456789abcdef.png 11.2 -->"
FIGURE = "<!-- echo:figure befc7ac4bb55f27f_figure_0123456789abcdef.png chart -->"


def test_picture_markers_are_left_out_and_the_words_stay():
    text = f"A qubit has two states.\n\n{MARK}\n\n{FIGURE}\n\nFig. 1. The two states.\n\nIt can hold both."
    assert text_to_summarize(text) == "A qubit has two states.\n\nFig. 1. The two states.\n\nIt can hold both."


def test_a_contents_block_keeps_its_titles():
    text = "<!-- echo:contents -->\n\nOne\n\n<!-- /echo:contents -->"
    assert text_to_summarize(text) == "One"


def test_the_gutenberg_notice_around_the_story_is_left_out():
    text = ("The Project Gutenberg eBook of X\n\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\n\nOnce upon a time.\n\n"
            "Dublin, 1904.\n\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\n\nUpdated editions will replace the previous one.")
    assert text_to_summarize(text) == "Once upon a time.\n\nDublin, 1904."


def test_a_story_that_only_mentions_gutenberg_is_not_cut():
    text = "He read about Project Gutenberg.\n\n*** \n\nThe end of the Project Gutenberg story was near.\n\nMore words."
    assert text_to_summarize(text) == text


def test_never_empty():
    only = f"{MARK}"
    assert text_to_summarize(only) == only
    assert text_to_summarize("") == ""
