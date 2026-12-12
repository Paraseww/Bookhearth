from app.services.listening.script import Unit, cinematic_units, find_start, narrator_units


def _units(*texts):
    return [Unit(t, "v", 0.35, str(i)) for i, t in enumerate(texts)]


def test_paragraph_and_heading_gaps():
    text = "Chapter One\n\nIt was a dark\nand stormy night.\n\nThe end."
    units = narrator_units(text, "af_heart")
    assert [u.text for u in units] == ["Chapter One", "It was a dark and stormy night.", "The end."]
    assert [u.gap_after_s for u in units] == [0.6, 0.35, 0.0]
    assert all(u.voice == "af_heart" for u in units)


def test_keys_change_with_voice_and_text():
    a = narrator_units("Hello there.", "af_heart")[0]
    assert a.key == narrator_units("Hello there.", "af_heart")[0].key
    assert len(a.key) == 32
    assert a.key != narrator_units("Hello there.", "bm_george")[0].key
    assert a.key != narrator_units("Hello there!", "af_heart")[0].key


def test_cinematic_turn_gaps():
    segments = [
        {"speaker": "Narrator", "gender": "neutral", "text": "He came in.\n\nHe sat down."},
        {"speaker": "Doctor", "gender": "male", "text": "Good evening."},
    ]
    units = cinematic_units(segments, lambda speaker: "v_" + speaker)
    assert [u.text for u in units] == ["He came in.", "He sat down.", "Good evening."]
    assert [u.voice for u in units] == ["v_Narrator", "v_Narrator", "v_Doctor"]
    assert [u.gap_after_s for u in units] == [0.35, 0.25, 0.0]


def test_start_by_snippet():
    units = _units("Opening words here.", "“Why,” said the Doctor, hello.", "Another one.")
    assert find_start(units, "why, said the", 0.0) == 1


def test_start_falls_back_to_fraction():
    units = _units("one a", "two b", "three c", "four d")
    assert find_start(units, "nothing like it", 0.5) == 2
    assert find_start(units, "", 0.0) == 0


def test_same_snippet_twice_takes_nearest():
    units = _units("Same start a.", "Middle.", "Same start b.", "Tail.")
    assert find_start(units, "same start", 0.0) == 0
    assert find_start(units, "same start", 0.6) == 2
