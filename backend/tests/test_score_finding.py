"""Scoring harness: answer key from truth vs OCR, and found / missed / false-alarm counts."""
from scripts import score_finding
from scripts.score_finding import answer_key, hits, parse_pages, score

TRUTH = """# Part 2: A Walk by the River

The boat drifted past the mill, sailing with her, then the bridge came.

Then they rested. She said "I'm tired."

- "Please bring the blue umbrella."
- "The fence is broken."

The end of it. They slept well that night and woke up early, ready for a new day of rowing and fishing."""

OCR = """## Part 2 2

## A Walk by the River

The boat drifted past the rnill, sailing witb her, then

the bridge came.

Then they rested. She said "I’m tired."

- "The fence is broken."

The endof it. They slept well that night and woke up early, ready for a new day of rowing and fishing.

**Notes**

- · "Pleasc bring the blue umbrella.\""""


def _key(truth, ocr):
    return [(e["kind"], e["what"], ocr[e["start"]:e["end"]]) for e in answer_key(truth, ocr)]


def test_identical_text_has_no_errors():
    assert answer_key(TRUTH, TRUTH) == []


def test_formatting_differences_are_not_errors():
    truth = "# Title\n\nHe said 'I’m fine.'\n\n- one item"
    ocr = "## Title\n\nHe  said 'I'm fine.'\n\n* one item"
    assert answer_key(truth, ocr) == []


def test_answer_key_word_errors():
    word = [(what, text) for kind, what, text in _key(TRUTH, OCR) if kind == "word"]
    assert ("extra", "2") in word
    assert ("replace", "rnill") in word
    assert ("replace", "witb") in word
    assert ("replace", "endof") in word
    # The moved list item is aligned with its truth text, so "Pleasc" is a word error too.
    assert ("replace", "Pleasc") in word
    assert len(word) == 5


def test_answer_key_layout_errors():
    layout = [(what, text) for kind, what, text in _key(TRUTH, OCR) if kind == "layout"]
    # Title split in two counts once; one paragraph split; one list item moved into Notes.
    assert [what for what, _ in layout] == ["split", "split", "moved"]
    assert layout[1][1] == "then\n\nthe"
    assert "blue umbrella" in layout[2][1]


def test_missing_word_is_a_point_error_matched_within_one_word():
    truth = "He walked to the old store."
    ocr = "He walked to the store."
    (err,) = answer_key(truth, ocr)
    assert err["what"] == "missing" and err["start"] == err["end"]
    at = ocr.index("store")
    assert hits({"start": at, "end": at + 5}, err)
    assert not hits({"start": 0, "end": 2}, err)


def test_score_counts_each_error_and_spot_once():
    errors = [
        {"start": 0, "end": 5, "kind": "word"},
        {"start": 10, "end": 15, "kind": "word"},
        {"start": 30, "end": 32, "kind": "layout"},
    ]
    spots = [
        {"start": 1, "end": 2, "kind": "word", "detector": "a", "reason": ""},
        {"start": 3, "end": 4, "kind": "word", "detector": "a", "reason": ""},  # same error again
        {"start": 50, "end": 52, "kind": "word", "detector": "a", "reason": ""},  # false alarm
        {"start": 31, "end": 31, "kind": "layout", "detector": "b", "reason": ""},
    ]
    result = score(errors, spots)
    assert result["word"]["found"] == 1 and result["word"]["errors"] == 2
    assert result["word"]["recall"] == 0.5
    assert result["word"]["spots"] == 3 and result["word"]["hits"] == 2
    assert result["word"]["precision"] == 2 / 3
    assert result["layout"]["recall"] == 1.0 and result["layout"]["precision"] == 1.0
    assert [s["start"] for s in result["false_alarms"]] == [50]
    assert [e["start"] for e in result["missed"]] == [10]


def test_spots_match_only_errors_of_their_own_kind():
    # A wide layout spot covering a word error does not find it, and a word spot inside a
    # layout error does not find that; each is a false alarm for its own kind.
    errors = [{"start": 5, "end": 8, "kind": "word"}, {"start": 40, "end": 60, "kind": "layout"}]
    spots = [
        {"start": 0, "end": 20, "kind": "layout", "detector": "wide", "reason": ""},
        {"start": 45, "end": 48, "kind": "word", "detector": "words", "reason": ""},
    ]
    result = score(errors, spots)
    assert result["word"]["found"] == 0 and result["word"]["hits"] == 0
    assert result["layout"]["found"] == 0 and result["layout"]["hits"] == 0
    assert len(result["missed"]) == 2 and len(result["false_alarms"]) == 2


def test_repeated_extra_word_matches_either_copy():
    # "2 2": which copy is the extra one is arbitrary, so a spot on either copy finds it.
    truth = "Walk 2 by the river."
    ocr = "Walk 2 2 by the river."
    (err,) = answer_key(truth, ocr)
    assert err["what"] == "extra"
    first, second = ocr.index("2"), ocr.rindex("2")
    assert hits({"start": first, "end": first + 1}, err)
    assert hits({"start": second, "end": second + 1}, err)
    assert not hits({"start": ocr.index("river"), "end": ocr.index("river") + 5}, err)


def test_parse_pages(sample_pdf):
    assert parse_pages("3-5", sample_pdf) == [3, 4, 5]
    assert parse_pages("2", sample_pdf) == [2]
    assert parse_pages(None, sample_pdf) == [1, 2, 3]


def test_pdf_and_pages_reach_the_detectors(tmp_path, sample_pdf, monkeypatch, capsys):
    seen = []
    monkeypatch.setitem(score_finding.DETECTORS, "recorder", lambda text, context: seen.append(context) or [])
    (tmp_path / "t.md").write_text(TRUTH)
    (tmp_path / "o.md").write_text(OCR)
    argv = ["--truth", str(tmp_path / "t.md"), "--ocr", str(tmp_path / "o.md"), "--detectors", "recorder"]
    assert score_finding.main(argv + ["--pdf", sample_pdf, "--pages", "2-3"]) == 0
    assert seen[0]["pdf_path"] == sample_pdf and seen[0]["pages"] == [2, 3]
    assert "s per page" in capsys.readouterr().out


def test_harness_reports_regions_and_errors_found_only_through_them(tmp_path, monkeypatch, capsys):
    truth = "The boat drifted towards the harbour. Nobody was waiting there today."
    ocr = "The boat drifted towards the\n\nharbour. Nobody was waiting there today."
    cut = ocr.index("\n\n")
    region = {"start": 0, "end": cut + 4, "kind": "layout", "detector": "regions", "reason": "region: test"}
    monkeypatch.setitem(score_finding.DETECTORS, "fake_region", lambda text, context: [dict(region)])
    (tmp_path / "t.md").write_text(truth)
    (tmp_path / "o.md").write_text(ocr)
    argv = ["--truth", str(tmp_path / "t.md"), "--ocr", str(tmp_path / "o.md"), "--detectors", "fake_region"]
    assert score_finding.main(argv) == 0
    out = capsys.readouterr().out
    assert "regions (union):" in out and f"{cut + 4} chars" in out
    assert "errors found only via regions: 1" in out
