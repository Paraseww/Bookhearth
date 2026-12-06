"""Saved chapter summaries, trimmed to about two minutes of speech."""
from app.services import summary_store as ss


def _words(n, end="."):
    return " ".join(f"w{i}" for i in range(n)) + end


def test_saved_summary_round_trip_and_version(tmp_path):
    path = ss.summary_path(str(tmp_path), "bk", "bk_ch_1")
    assert path.endswith("bk_bk_ch_1.summary.json")
    assert ss.read_summary(path) is None
    ss.write_summary(path, {"quick_summary": "S.", "key_takeaways": ["a"], "discussion_question": "Q?"})
    assert ss.read_summary(path) == {"quick_summary": "S.", "key_takeaways": ["a"], "discussion_question": "Q?"}
    # An older saved shape is ignored (made again on the next click).
    (tmp_path / "bk_bk_ch_1.summary.json").write_text('{"version": 0, "quick_summary": "old"}')
    assert ss.read_summary(path) is None
    (tmp_path / "bk_bk_ch_1.summary.json").write_text("not json")
    assert ss.read_summary(path) is None


def test_short_text_is_kept_whole():
    assert ss.trim_words("One two. Three four.", 10) == "One two. Three four."


def test_long_text_is_cut_at_the_last_sentence_end_within_the_limit():
    text = "First sentence here. " + "Second " * 10 + "end. Third goes on and on."
    out = ss.trim_words(text, 15)
    assert out == "First sentence here. " + "Second " * 10 + "end."
    assert len(out.split()) <= 15


def test_a_cut_with_no_sentence_end_stops_at_a_word_with_an_ellipsis():
    out = ss.trim_words(_words(50, end=""), 10)
    assert out == " ".join(f"w{i}" for i in range(10)) + "…"


def test_fit_summary_keeps_about_two_minutes():
    data = {"quick_summary": _words(400), "key_takeaways": [_words(40), "Short point.", "", _words(5), "extra"],
            "discussion_question": "Why?"}
    out = ss.fit_summary(data)
    assert len(out["quick_summary"].split()) <= ss.SUMMARY_MAX_WORDS
    assert len(out["key_takeaways"]) == 3
    assert all(len(t.split()) <= ss.POINT_MAX_WORDS for t in out["key_takeaways"])
    assert out["key_takeaways"][1] == "Short point."
    assert out["discussion_question"] == "Why?"
    assert ss.SUMMARY_MAX_WORDS + 3 * ss.POINT_MAX_WORDS <= 330


def test_spoken_summary_reads_summary_then_key_points():
    text = ss.spoken_summary({"quick_summary": "Para one.\n\nPara two.", "key_takeaways": ["Alpha.", "Beta"],
                              "discussion_question": "Q?"})
    assert text == "Para one.\n\nPara two.\n\nKey points.\n\nAlpha.\n\nBeta."
    assert ss.spoken_summary({"quick_summary": "Only.", "key_takeaways": []}) == "Only."
