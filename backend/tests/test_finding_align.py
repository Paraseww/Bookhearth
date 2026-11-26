"""Lining up words read from page pictures with the words of the chapter text."""
from app.services.finding.align import chapter_index, norm, opcodes, read_words, text_words


def test_norm_ignores_case_quotes_and_punctuation():
    assert norm("“Don’t,”") == norm("don't") == "don't"
    assert norm("'dont'") == "dont"
    assert norm("well-known.") == "wellknown"
    assert norm("—") == ""


def test_text_words_have_spans_blocks_and_skip_markers():
    text = "## A Title\n\n1. First item here.\n\n<!-- image -->\n\nShe said “yes—no.”"
    words = text_words(text)
    assert [w.norm for w in words] == ["a", "title", "first", "item", "here", "she", "said", "yes", "no"]
    assert [text[w.start:w.end] for w in words][-2:] == ["yes", "no"]
    assert words[0].heading and not words[2].heading
    assert words[0].block == 0 and words[2].block == 1 and words[-1].block == 3


def test_read_words_join_a_word_hyphenated_at_a_line_end():
    lines = [
        ([("a", {"conf": 95.0}), ("small", {"conf": 95.0}), ("exam-", {"conf": 90.0})], {"page": 1}),
        ([("ple", {"conf": 80.0}), ("ends", {"conf": 96.0})], {"page": 1}),
    ]
    words = read_words(lines)
    assert [w.norm for w in words] == ["a", "small", "example", "ends"]
    assert words[2].info["conf"] == 80.0  # the lower of the two parts
    assert words[2].info["page"] == 1


def test_read_words_split_long_dashes_and_drop_punctuation():
    words = read_words([(["one—two", "–", "three"], {})])
    assert [w.norm for w in words] == ["one", "two", "three"]


def test_hyphen_inside_a_line_is_kept():
    words = read_words([(["a", "well-known", "fact"], {})])
    assert [w.norm for w in words] == ["a", "wellknown", "fact"]


def test_chapter_index_maps_read_words_to_chapter_words():
    read = read_words([(["the", "cat", "sat", "on", "mat"], {})])
    chapter = text_words("The cot sat on the mat.")
    where = chapter_index(opcodes(read, chapter))
    assert where[0] == (0, 1)
    assert where[1] == (1, 2)  # "cat" stands for "cot"
    assert where[4] == (5, 6)


def test_doubled_quote_marks_from_a_broken_font_are_ignored():
    # Some PDFs store each quote twice: the quote and a modifier prime (U+02BA / U+02B9).
    assert norm("\"ʺwould") == norm('"would') == "would"
    assert norm("you\"ʺ") == "you"
    assert norm("It'ʹs") == norm("It's") == "it's"
    assert norm("ʺwordʺ") == "word"
