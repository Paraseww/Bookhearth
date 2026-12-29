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


def test_fit_summary_never_cuts_text_and_keeps_three_points():
    data = {"quick_summary": _words(380), "key_takeaways": [_words(40), "Short point.", "", "Third.", "extra"],
            "discussion_question": "Why?"}
    out = ss.fit_summary(data)
    assert out["quick_summary"] == data["quick_summary"]
    assert out["key_takeaways"] == [_words(40), "Short point.", "Third."]
    assert out["discussion_question"] == "Why?"


def test_only_a_summary_far_over_the_target_is_shortened():
    assert ss.SUMMARY_TARGET_WORDS == 250
    assert not ss.needs_shortening({"quick_summary": _words(ss.SHORTEN_ABOVE_WORDS)})
    assert ss.needs_shortening({"quick_summary": _words(ss.SHORTEN_ABOVE_WORDS + 1)})
    assert ss.SHORTEN_ABOVE_WORDS == 400


def test_spoken_summary_reads_summary_then_key_points():
    text = ss.spoken_summary({"quick_summary": "Para one.\n\nPara two.", "key_takeaways": ["Alpha.", "Beta"],
                              "discussion_question": "Q?"})
    assert text == "Para one.\n\nPara two.\n\nKey points.\n\nAlpha.\n\nBeta."
    assert ss.spoken_summary({"quick_summary": "Only.", "key_takeaways": []}) == "Only."


def test_a_saved_summary_remembers_which_ai_made_it(tmp_path):
    """A report about a bad answer names the AI that gave it, not the one in use today (2026-12-29)."""
    path = str(tmp_path / "s.json")
    ss.write_summary(path, {"quick_summary": "S.", "key_takeaways": [], "provider": "grok"})
    assert ss.read_summary(path)["provider"] == "grok"
