"""Rule-based issue finder: marks broken spots in chapter text without AI."""
from app.services.quality_check import find_issues, is_too_short, split_blocks

CLEAN = """# Chapter 3: Men Go to Their Caves

Men and women cope with stress differently. "Are you okay?" she asked. He said, "I'm fine."

## WHAT THE MARTIANS LEARNED

1. First item of the list.
2. Second item, with a comma.

- a bullet point
- another one

| Martians | Venusians |
|---|---|
| caves | talk |

<!-- echo:contents -->
- Chapter 1: Beginnings {{page:3}}
- Chapter 2: Middles {{page:9}}
<!-- /echo:contents -->

Dr. McDonald bought an iPhone and studied for a PhD in the U.S. last year.

He visited www.example.com and wrote to mail@example.com, e.g. on Mondays.

His JavaScript and PowerPoint skills were fine. The end."""


def _codes(text):
    return [(i["code"], i["anchor"]) for i in find_issues(text)]


def test_clean_markdown_has_no_issues():
    assert find_issues(CLEAN) == []


def test_split_blocks():
    assert split_blocks("A.\n\n\n  B.\n\n") == ["A.", "B."]


def test_garbled_word_is_marked():
    text = "Fine sentence here.\n\nThe cafÃ© was closed and the stor�y ended."
    assert _codes(text) == [("garbled", "cafÃ©"), ("garbled", "stor�y")]
    assert all(i["block"] == 1 and i["kind"] == "ai" for i in find_issues(text))


def test_missing_space_after_full_stop():
    assert _codes("They were together.Though apart, they talked.") == [("missing_space", "together.Though")]
    assert find_issues("They were together.Though apart.")[0]["kind"] == "free"


def test_glued_words_from_ocr():
    assert _codes("Men are from Mars and women are fromVenus today.") == [("glued_words", "fromVenus")]
    assert find_issues("women are fromVenus.")[0]["kind"] == "ai"


def test_repeated_camel_word_is_a_name_not_an_error():
    assert find_issues("Open the sendMoney app. Then sendMoney again.") == []


def test_sentence_split_in_two_paragraphs():
    text = "A fine paragraph.\n\nSo many times a woman wants to share her day, and her husband,\n\nthinking he is helping, interrupts her."
    issues = find_issues(text)
    assert [(i["code"], i["block"], i["kind"]) for i in issues] == [("broken_lines", 1, "free")]
    assert issues[0]["anchor"] == "wants to share her day, and her husband,"  # last 8 words


def test_lists_headings_and_tables_are_not_split_sentences():
    text = "## a heading in lower case\n\nand then text.\n\n- a list item\n\nand more text.\n\n| a | b |\n\nlower start."
    assert find_issues(text) == []


def test_ids_are_stable_and_unique():
    text = "The cafÃ© opened.\n\nwomen are fromVenus here and the cafÃ© too."
    first, second = find_issues(text), find_issues(text)
    assert [i["id"] for i in first] == [i["id"] for i in second]
    assert len({i["id"] for i in first}) == len(first) == 3


def test_anchor_is_inside_its_block():
    text = "Intro.\n\nThe cafÃ© was here, together.Though, fromVenus they came,\n\nand stayed."
    blocks = split_blocks(text)
    for issue in find_issues(text):
        assert issue["anchor"] in blocks[issue["block"]]
        assert issue["prepared"] is False


def test_too_short_only_for_long_chapters():
    assert is_too_short("Only a line.", expected_words=2000, kind="chapter") is True
    assert is_too_short("", expected_words=500, kind="chapter") is True
    assert is_too_short("word " * 300, expected_words=500, kind="chapter") is False
    assert is_too_short("Only a line.", expected_words=100, kind="chapter") is False
    assert is_too_short("# Contents", expected_words=900, kind="front") is False


def test_missing_space_after_comma():
    assert _codes("looking through their telescopes,discovered the Venusians.") == [
        ("missing_space", "telescopes,discovered")]


def test_numbers_with_commas_are_fine():
    assert find_issues("It cost 1,000 dollars, or 2,500 at most.") == []


def test_same_word_twice_in_a_block_gets_two_ids():
    issues = find_issues("The cafÃ© and the cafÃ© again.")
    assert len(issues) == 2 and issues[0]["id"] != issues[1]["id"]
