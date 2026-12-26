from app.services.listening.script import (
    NUMBER_GAP_S,
    OPENING_GAP_S,
    Unit,
    cinematic_units,
    find_start,
    narrator_units,
    start_at_sentence,
)


def _units(*texts):
    return [Unit(t, "v", 0.35, str(i)) for i, t in enumerate(texts)]


def test_paragraph_and_heading_gaps():
    text = "Chapter One\n\nIt was a dark\nand stormy night.\n\nThe end."
    units = narrator_units(text, "af_heart")
    assert [u.text for u in units] == ["Chapter One", "It was a dark and stormy night.", "The end."]
    assert [u.gap_after_s for u in units] == [OPENING_GAP_S, 0.35, 0.0]  # a chapter opening, then the text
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


def test_a_snippet_cut_in_the_middle_of_a_word_still_finds_its_paragraph():
    units = _units("Chapter One", "Mara opened the green door at noon.", "On the table lay a folded map. Its corners were brown.", "Outside.")
    assert find_start(units, "On the table lay a folded map. Its corne", 0.1) == 2
    assert find_start(units, "o", 0.0) == 0  # one cut word alone says nothing


def test_start_falls_back_to_fraction():
    units = _units("one a", "two b", "three c", "four d")
    assert find_start(units, "nothing like it", 0.5) == 2
    assert find_start(units, "", 0.0) == 0


def test_same_snippet_twice_takes_nearest():
    units = _units("Same start a.", "Middle.", "Same start b.", "Tail.")
    assert find_start(units, "same start", 0.0) == 0
    assert find_start(units, "same start", 0.6) == 2


# ---- Chapter opening (user, 2026-12-16): "Chapter One." short pause, the title, a longer pause, then the text. ----

def _opening(text):
    return [(u.text, u.gap_after_s) for u in narrator_units(text, "v")[:3]]


def test_bare_numeral_and_title_become_chapter_number_then_title():
    text = "I\n\nThe Birth of the Prince and the Pauper\n\nIn the ancient city of London, a boy was born."
    assert _opening(text) == [("Chapter I", NUMBER_GAP_S), ("The Birth of the Prince and the Pauper", OPENING_GAP_S),
                              ("In the ancient city of London, a boy was born.", 0.0)]


def test_bare_digit_or_number_word_gets_chapter_too():
    assert _opening("12\n\nThe Storm\n\nRain fell.")[0] == ("Chapter 12", NUMBER_GAP_S)
    assert _opening("SEVEN\n\nThe Storm\n\nRain fell.")[0] == ("Chapter SEVEN", NUMBER_GAP_S)


def test_chapter_number_without_title_pauses_before_the_text():
    text = "CHAPTER III.\n\nNot all that Mrs. Bennet could ask was enough.\n\nMore."
    assert _opening(text)[0] == ("CHAPTER III.", OPENING_GAP_S)


def test_chapter_number_and_title_in_one_line_are_kept():
    text = "Chapter 3: Men Go to Their Caves\n\nOne of the biggest differences is here.\n\nMore."
    assert _opening(text)[0] == ("Chapter 3: Men Go to Their Caves", OPENING_GAP_S)


def test_chapter_word_never_doubled():
    text = "Chapter 3\n\nThe Cave\n\nOne of the biggest differences is here."
    assert _opening(text)[:2] == [("Chapter 3", NUMBER_GAP_S), ("The Cave", OPENING_GAP_S)]


def test_numeral_followed_by_a_sentence_has_no_title():
    text = "II\n\nLet us skip a number of years.\n\nLondon was old."
    assert _opening(text)[:2] == [("Chapter II", OPENING_GAP_S), ("Let us skip a number of years.", 0.35)]


def test_section_name_without_number_pauses_before_the_text():
    text = "Preface\n\nI will set down a tale.\n\nMore."
    assert _opening(text) == [("Preface", OPENING_GAP_S), ("I will set down a tale.", 0.35), ("More.", 0.0)]


def test_text_without_a_heading_starts_as_it_is():
    text = "I will set down a tale as it was told to me.\n\nMore."
    assert _opening(text)[0] == ("I will set down a tale as it was told to me.", 0.35)
    text = "Yes, it was over\n\nMore."  # a short line, but more than a name: no full stop is not enough
    assert _opening(text)[0] == ("Yes, it was over", 0.35)


def test_only_the_first_paragraph_counts():
    text = "It began.\n\nIV\n\nThe End\n\nDone."
    assert [u.text for u in narrator_units(text, "v")] == ["It began.", "IV", "The End", "Done."]


def test_numeral_glued_to_its_title_is_split():
    text = "V Tom as a Patrician\n\nTom Canty, left alone, made good use of his time.\n\nMore."
    assert _opening(text)[:2] == [("Chapter V", NUMBER_GAP_S), ("Tom as a Patrician", OPENING_GAP_S)]
    text = 'XIV “Le Roi Est Mort—Vive le Roi”\n\nToward daylight, Tom woke.\n\nMore.'
    assert _opening(text)[:2] == [("Chapter XIV", NUMBER_GAP_S), ("“Le Roi Est Mort—Vive le Roi”", OPENING_GAP_S)]


def test_sentence_starting_with_i_is_not_split():
    assert _opening("I Remember\n\nIt was cold.\n\nMore.")[0] == ("I Remember", OPENING_GAP_S)
    assert _opening("I will set down a tale.\n\nMore.")[0] == ("I will set down a tale.", 0.35)



# ---- Resume at the sentence (user, 2026-12-16): not the start of the paragraph. ----

PARA = "Tom got up hungry. He sauntered away, thinking. \u201cMind thy manners!\u201d said the guard. Tom went on."


def test_first_unit_starts_at_the_sentence():
    units = narrator_units(f"Intro.\n\n{PARA}\n\nNext.", "v")
    cut = start_at_sentence(units, 1, "He sauntered away, ")
    assert cut[1].text == "He sauntered away, thinking. \u201cMind thy manners!\u201d said the guard. Tom went on."
    assert cut[1].key != units[1].key and cut[1].gap_after_s == units[1].gap_after_s
    assert cut[0] == units[0] and cut[2] == units[2]  # only the first unit of the session changes


def test_sentence_starting_with_a_quote_mark():
    units = narrator_units(PARA, "v")
    assert start_at_sentence(units, 0, "Mind thy manners!")[0].text.startswith("\u201cMind thy manners!")


def test_snippet_cut_mid_word_still_matches():
    units = narrator_units(PARA, "v")
    assert start_at_sentence(units, 0, "Tom went o")[0].text == "Tom went on."


def test_sentence_not_found_keeps_the_paragraph():
    units = narrator_units(PARA, "v")
    assert start_at_sentence(units, 0, "Nothing like this") == units
    assert start_at_sentence(units, 0, "") == units
    assert start_at_sentence([], 0, "Tom") == []


# ---------------------------------------------------------------- character voices (2026-12-17)
def _cast_units(text, who, voices, narrator="af_heart"):
    from app.services.dialogue.quotes import find_quotes
    from app.services.listening.script import narration_paragraphs, narrator_units, with_cast

    units = narrator_units(text, narrator)
    paras = narration_paragraphs(text)
    return units, with_cast(units, paras, find_quotes(paras), who, lambda s: voices.get(s, narrator))


def test_cast_units_split_quotes_and_keep_all_words():
    text = 'Tom came in.\n\n"Let me in!" cried Tom. "Now!"\n\nThe guard laughed.'
    units, cast = _cast_units(text, {1: "Tom", 2: "Tom"}, {"Tom": "am_fenrir"})
    assert len(cast) == len(units)  # one unit per paragraph: resume and read-along stay as they are
    assert cast[0] == units[0] and cast[2] == units[2]  # no quote: unchanged, same cache key
    u = cast[1]
    assert u.text == units[1].text
    assert [(u.text[a:b], v) for a, b, v in u.pieces] == [
        ('"Let me in!"', "am_fenrir"), ("cried Tom.", "af_heart"), ('"Now!"', "am_fenrir")]
    assert u.key != units[1].key


def test_narrator_quotes_stay_one_piece():
    text = 'He read the sign: "Keep out."'
    units, cast = _cast_units(text, {1: "narrator"}, {})
    assert cast == units and cast[0].pieces == ()


def test_chapter_opening_still_applies():
    from app.services.listening.script import NUMBER_GAP_S, OPENING_GAP_S

    text = 'IV\n\nThe Prince\n\n"Hello," said Tom.'
    units, cast = _cast_units(text, {1: "Tom"}, {"Tom": "am_fenrir"})
    assert [u.gap_after_s for u in cast[:2]] == [NUMBER_GAP_S, OPENING_GAP_S]
    assert cast[2].pieces


def test_resume_inside_a_cast_paragraph_cuts_the_pieces():
    from app.services.listening.script import start_at_sentence

    text = '"Let me in!" cried Tom. "Now!"'
    _, cast = _cast_units(text, {1: "Tom", 2: "Tom"}, {"Tom": "am_fenrir"})
    cut = start_at_sentence(cast, 0, "cried Tom")[0]
    assert cut.text == 'cried Tom. "Now!"'
    assert [(cut.text[a:b], v) for a, b, v in cut.pieces] == [("cried Tom.", "af_heart"), ('"Now!"', "am_fenrir")]


def test_note_number_after_a_quote_stays_with_the_quote():
    # Prince and the Pauper ch XVII: 'I shall hang!"17' put "17" in a narrator piece of its own, read "seventeen".
    text = 'He cried, "I shall hang!"17 A voice came.'
    _, cast = _cast_units(text, {1: "Hugo"}, {"Hugo": "am_puck"})
    u = cast[0]
    assert [(u.text[a:b], v) for a, b, v in u.pieces] == [
        ("He cried,", "af_heart"), ('"I shall hang!"17', "am_puck"), ("A voice came.", "af_heart")]


def test_note_number_ending_the_paragraph_stays_with_the_quote():
    text = '"The Duke shall not die!"7'
    _, cast = _cast_units(text, {1: "Edward"}, {"Edward": "am_fenrir"})
    assert [(cast[0].text[a:b], v) for a, b, v in cast[0].pieces] == [('"The Duke shall not die!"7', "am_fenrir")]


def test_a_year_after_a_quote_is_not_a_note_number():
    text = 'He wrote "The End"1999 times, said Tom.'
    units, cast = _cast_units(text, {1: "Tom"}, {"Tom": "am_fenrir"})
    # Not swallowed as a note number; "1999" glued to the quote can't be cut off, so the narrator reads it all.
    assert cast[0] == units[0] and cast[0].pieces == ()


# ---------------------------------------------------------------- voice piece check (2026-12-20)
def _problems(text, pieces):
    from app.services.listening.script import piece_problems

    return piece_problems(text, tuple(pieces))


def test_good_pieces_have_no_problems():
    text = '"Let me in!" cried Tom. "Now!"'
    assert _problems(text, [(0, 12, "C"), (13, 23, "N"), (24, 30, "C")]) == []


def test_lost_text_is_a_problem():
    text = '"Let me in!" cried Tom. "Now!"'
    assert _problems(text, [(0, 12, "C"), (24, 30, "C")])  # "cried Tom." never spoken


def test_doubled_text_is_a_problem():
    text = '"Let me in!" cried Tom.'
    assert _problems(text, [(0, 12, "C"), (5, 23, "N")])


def test_word_cut_between_voices_is_a_problem():
    text = 'He cried, "I shall hang!"17 A voice came.'
    assert _problems(text, [(0, 9, "N"), (10, 25, "C"), (25, 41, "N")])  # "17" alone in the narrator's piece


def test_quote_mark_cut_from_its_word_is_a_problem():
    # A letter: 'Harriet, "You' -> the second opening mark went to one voice, "You" to the other.
    text = '"My dear Harriet, "You will laugh."'
    assert _problems(text, [(0, 19, "C"), (19, 35, "N")])


def test_a_dash_between_voices_is_fine():
    text = '"I have seen them both\u2014" "Then it is so."'
    assert _problems(text, [(0, 24, "C"), (25, 41, "D")]) == []


def test_bad_pieces_fall_back_to_the_narrator():
    # The letter case end to end: the whole paragraph is read by the narrator, every word once.
    text = 'Tom came in.\n\n"My dear Harriet, "You will laugh when you know where I am gone."'
    units, cast = _cast_units(text, {1: "Lydia", 2: "Lydia"}, {"Lydia": "af_bella"})
    assert cast[1] == units[1] and cast[1].pieces == ()


def test_a_letter_over_several_paragraphs_is_one_quote_in_its_writer_voice():
    from app.services.tts_service import TTSService

    md = 'She wrote:\n\n"My dear Harriet,\n\n"You will laugh when you know where I am gone.\n\n"Lydia Bennet."'
    prepared = TTSService(audio_dir="unused").prepare_text_for_speech(md)
    units, cast = _cast_units(prepared, {1: "Lydia"}, {"Lydia": "af_bella"})
    assert [u.text for u in cast] == ["She wrote:", '"My dear Harriet,',
                                      '"You will laugh when you know where I am gone.', '"Lydia Bennet."']
    assert cast[0] == units[0]
    for u in cast[1:]:
        assert [(u.text[a:b], v) for a, b, v in u.pieces] == [(u.text, "af_bella")]
