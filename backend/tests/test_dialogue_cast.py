"""One cast per book: who speaks each quote, and each character's fixed voice."""
from app.services.dialogue.cast import apply_answer, assign_voices, new_cast, voice_of
from app.services.dialogue.quotes import Quote

FEMALE = ["af_bella", "af_nicole"]
MALE = ["am_fenrir", "am_puck"]


def _quotes(n):
    return [Quote(q=i) for i in range(1, n + 1)]


def _answer(chars, speakers):
    return {"characters": [{"name": n, "gender": g} for n, g in chars],
            "quotes": [{"q": q, "speaker": s} for q, s in speakers.items()]}


def test_new_character_gets_next_free_voice():
    cast = new_cast()
    who = apply_answer(cast, _answer([("Tom", "male"), ("Nan", "female")], {1: "Tom", 2: "Nan", 3: "Tom"}),
                       _quotes(3), "ch1")
    assert who == {1: "Tom", 2: "Nan", 3: "Tom"}
    assign_voices(cast, {"Tom", "Nan"}, FEMALE, MALE)
    assert voice_of(cast, "Tom", "af_heart") == "am_fenrir"
    assert voice_of(cast, "Nan", "af_heart") == "af_bella"


def test_voice_never_changes():
    cast = new_cast()
    apply_answer(cast, _answer([("Tom", "male")], {1: "Tom"}), _quotes(1), "ch1")
    assign_voices(cast, {"Tom"}, FEMALE, MALE)
    # A later chapter where a new man speaks far more than Tom: Tom keeps his voice.
    apply_answer(cast, _answer([("Edward", "male"), ("Tom", "male")], {q: "Edward" for q in range(1, 10)}),
                 _quotes(9), "ch2")
    assign_voices(cast, {"Edward"}, FEMALE, MALE)
    assert voice_of(cast, "Tom", "af_heart") == "am_fenrir"
    assert voice_of(cast, "Edward", "af_heart") == "am_puck"


def test_known_names_reused_case_insensitive():
    cast = new_cast()
    apply_answer(cast, _answer([("Prince Edward", "male")], {1: "Prince Edward"}), _quotes(1), "ch1")
    who = apply_answer(cast, _answer([("prince edward", "male")], {1: "PRINCE EDWARD"}), _quotes(1), "ch2")
    assert who == {1: "Prince Edward"}
    assert list(cast["characters"]) == ["Prince Edward"]
    assert cast["characters"]["Prince Edward"]["lines"] == 2


def test_pool_exhausted_shares_minor_voice_not_in_same_chapter():
    cast = new_cast()
    apply_answer(cast, _answer([("Tom", "male"), ("John", "male")], {1: "Tom", 2: "Tom", 3: "John"}), _quotes(3), "ch1")
    assign_voices(cast, {"Tom", "John"}, FEMALE, MALE)
    # ch2: a third man speaks with Tom; John is not in ch2, so the new man shares John's (minor) voice.
    apply_answer(cast, _answer([("Hugo", "male"), ("Tom", "male")], {1: "Hugo", 2: "Tom"}), _quotes(2), "ch2")
    assign_voices(cast, {"Hugo", "Tom"}, FEMALE, MALE)
    assert voice_of(cast, "Hugo", "af_heart") == voice_of(cast, "John", "af_heart") == "am_puck"
    assert voice_of(cast, "Tom", "af_heart") == "am_fenrir"


def test_narrator_and_blank_speakers_stay_with_the_narrator():
    cast = new_cast()
    who = apply_answer(cast, _answer([("Voice", "unknown")], {1: "narrator", 2: "Voice", 3: "Ghost", 4: ""}),
                       _quotes(4), "ch1")
    assign_voices(cast, set(who.values()), FEMALE, MALE)
    assert who[1] == "narrator" and who[4] == "narrator"
    # Speakers of unknown gender (listed or not) get a voice of their own since 2026-12-17.
    assert voice_of(cast, "Voice", "af_heart") in FEMALE + MALE
    assert voice_of(cast, "Ghost", "af_heart") in FEMALE + MALE
    assert voice_of(cast, "narrator", "am_michael") == "am_michael"


def test_answers_for_quotes_not_in_the_chapter_are_ignored():
    cast = new_cast()
    who = apply_answer(cast, _answer([("Tom", "male")], {1: "Tom", 7: "Tom", "x": "Tom"}), _quotes(2), "ch1")
    assert who == {1: "Tom", 2: "narrator"}


def test_unknown_gender_speaker_still_gets_a_voice():
    # Fix 1: a speaker Claude could not place as male or female is no longer read by the narrator.
    cast = new_cast()
    apply_answer(cast, _answer([("Tom", "male"), ("The Voice", "unknown")], {1: "Tom", 2: "The Voice"}),
                 _quotes(2), "ch1")
    assign_voices(cast, {"Tom", "The Voice"}, FEMALE, MALE)
    voice = voice_of(cast, "The Voice", "af_heart")
    assert voice in FEMALE + MALE and voice != voice_of(cast, "Tom", "af_heart")


def test_known_characters_sent_to_claude_leave_out_one_off_unknowns():
    # Fix 4: unnamed one-line speakers no longer travel in every later prompt.
    from app.services.dialogue.step import known_characters

    cast = new_cast()
    apply_answer(cast, _answer([("Tom", "male"), ("A man", "unknown"), ("The Voice", "unknown")],
                               {1: "Tom", 2: "A man", 3: "The Voice", 4: "The Voice"}), _quotes(4), "ch1")
    names = [c["name"] for c in known_characters(cast)]
    assert names == ["Tom", "The Voice"]


def test_a_new_name_for_a_known_character_keeps_its_voice():
    # Fix 6: Claude says "Darcy" is the known "Mr. Darcy" (same_as): same character, same voice, in later chapters too.
    cast = new_cast()
    apply_answer(cast, _answer([("Mr. Darcy", "male")], {1: "Mr. Darcy"}), _quotes(1), "ch1")
    assign_voices(cast, {"Mr. Darcy"}, FEMALE, MALE)
    answer = {"characters": [{"name": "Darcy", "gender": "male", "same_as": "Mr. Darcy"}],
              "quotes": [{"q": 1, "speaker": "Darcy"}]}
    who = apply_answer(cast, answer, _quotes(1), "ch2")
    assert who == {1: "Mr. Darcy"} and list(cast["characters"]) == ["Mr. Darcy"]
    later = apply_answer(cast, {"characters": [], "quotes": [{"q": 1, "speaker": "darcy"}]}, _quotes(1), "ch3")
    assert later == {1: "Mr. Darcy"}
    from app.services.dialogue.step import known_characters
    assert known_characters(cast) == [{"name": "Mr. Darcy", "gender": "male", "also": ["Darcy"]}]


def test_same_as_an_unknown_name_is_a_new_character():
    cast = new_cast()
    answer = {"characters": [{"name": "Nan", "gender": "female", "same_as": "Nobody"}], "quotes": [{"q": 1, "speaker": "Nan"}]}
    assert apply_answer(cast, answer, _quotes(1), "ch1") == {1: "Nan"}
    assert list(cast["characters"]) == ["Nan"]


def test_quotes_prompt_carries_the_chapter_summary():
    from app.services.dialogue.step import quotes_prompt

    prompt = quotes_prompt("One", [], [Quote(q=1, text="Hi")], summary="Nan meets her brother Tom.")
    assert "Chapter summary: Nan meets her brother Tom." in prompt
    assert "Chapter summary" not in quotes_prompt("One", [], [Quote(q=1, text="Hi")])


def test_cast_chapter_sends_the_summary_with_every_call(monkeypatch):
    from app.services.dialogue import step

    monkeypatch.setattr(step, "QUOTES_PER_CALL", 2)
    seen = []

    def ask(title, known, quotes, summary="", **_):
        seen.append(summary)
        return {"characters": [], "quotes": [{"q": q.q, "speaker": "narrator"} for q in quotes]}, {}

    paragraphs = ['"A," said Tom.', '"B," said Nan.', '"C," said Tom.', '"D," said Nan.', '"E," said Tom.']
    step.cast_chapter(paragraphs, "One", "ch1", new_cast(), ask, FEMALE, MALE, lambda u, _: u,
                      summary="Tom and Nan argue.")
    assert seen == ["Tom and Nan argue."] * 3


def test_gender_learned_in_a_later_chapter_is_stored_and_voice_matches():
    cast = new_cast()
    apply_answer(cast, _answer([("Sam", "unknown")], {1: "Sam", 2: "Sam"}), _quotes(2), "ch1")
    assign_voices(cast, {"Sam"}, FEMALE, MALE)
    assert cast["characters"]["Sam"]["gender"] == "unknown"
    assert voice_of(cast, "Sam", "af_heart") == "af_bella"  # first free voice of either gender
    # Chapter 2 shows Sam is a man: the gender is kept for later chapters and Sam gets a man's voice.
    apply_answer(cast, _answer([("Sam", "male")], {1: "Sam"}), _quotes(1), "ch2")
    assign_voices(cast, {"Sam"}, FEMALE, MALE)
    assert cast["characters"]["Sam"]["gender"] == "male"
    assert voice_of(cast, "Sam", "af_heart") in MALE
    from app.services.dialogue.step import known_characters
    assert {"name": "Sam", "gender": "male"} in known_characters(cast)


def test_a_known_gender_is_never_flipped():
    cast = new_cast()
    apply_answer(cast, _answer([("Tom", "male")], {1: "Tom"}), _quotes(1), "ch1")
    assign_voices(cast, {"Tom"}, FEMALE, MALE)
    apply_answer(cast, _answer([("Tom", "female")], {1: "Tom"}), _quotes(1), "ch2")
    assign_voices(cast, {"Tom"}, FEMALE, MALE)
    assert cast["characters"]["Tom"]["gender"] == "male"
    assert voice_of(cast, "Tom", "af_heart") == "am_fenrir"


def test_genders_from_the_guide_fill_in_before_voices_are_given():
    from app.services.dialogue.cast import apply_genders

    cast = new_cast()
    apply_genders(cast, [{"name": "The Voice", "gender": "female"}, {"name": "Tom", "gender": "male"}])
    assert cast["characters"] == {}  # only a hint: no one gets a voice for not speaking
    # Claude cannot tell from the quotes: the guide's gender is used, so the first voice is already right.
    apply_answer(cast, _answer([("The Voice", "unknown")], {1: "The Voice", 2: "Tom"}), _quotes(2), "ch1")
    assign_voices(cast, {"The Voice", "Tom"}, FEMALE, MALE)
    assert cast["characters"]["The Voice"]["gender"] == "female"
    assert cast["characters"]["Tom"]["gender"] == "male"  # speaker Claude did not list at all
    assert voice_of(cast, "The Voice", "x") in FEMALE and voice_of(cast, "Tom", "x") in MALE


def test_guide_gender_fills_a_known_unknown_but_never_flips_one():
    from app.services.dialogue.cast import apply_genders

    cast = new_cast()
    apply_answer(cast, _answer([("Sam", "unknown"), ("Tom", "male")], {1: "Sam", 2: "Tom"}), _quotes(2), "ch1")
    assign_voices(cast, {"Sam", "Tom"}, FEMALE, MALE)
    apply_genders(cast, [{"name": "sam", "gender": "male"}, {"name": "Tom", "gender": "female"}])
    assign_voices(cast, set(), FEMALE, MALE)
    assert cast["characters"]["Sam"]["gender"] == "male" and voice_of(cast, "Sam", "x") in MALE
    assert cast["characters"]["Tom"]["gender"] == "male"


def test_claudes_own_gender_beats_the_guide_hint():
    from app.services.dialogue.cast import apply_genders

    cast = new_cast()
    apply_genders(cast, [{"name": "Alex", "gender": "male"}])
    apply_answer(cast, _answer([("Alex", "female")], {1: "Alex"}), _quotes(1), "ch1")
    assert cast["characters"]["Alex"]["gender"] == "female"


def test_cast_chapter_uses_the_chapter_characters():
    from app.services.dialogue import step

    prompts = []

    def ask(title, known, quotes, summary="", characters=(), **_):
        prompts.append(step.quotes_prompt(title, known, quotes, summary, characters))
        return {"characters": [], "quotes": [{"q": q.q, "speaker": "Nan"} for q in quotes]}, {}

    paragraphs = ['"A," she said.', '"B," she said.', '"C," she said.', '"D," she said.', '"E," she said.']
    cast = new_cast()
    who, _ = step.cast_chapter(paragraphs, "One", "ch1", cast, ask, FEMALE, MALE, lambda u, _: u,
                               characters=[{"name": "Nan", "gender": "female"}])
    assert set(who.values()) == {"Nan"}
    assert voice_of(cast, "Nan", "x") in FEMALE  # right from her first line
    assert 'Characters in this chapter: [{"name": "Nan", "gender": "female"}]' in prompts[0]


def test_an_exchange_is_shown_as_one_block_with_context_only_at_its_lead():
    from app.services.dialogue.quotes import find_quotes
    from app.services.dialogue.step import quotes_prompt

    quotes = find_quotes(['Maya came in. "Where were you?" asked Maya.', '"Out."', '"Where?"', '"Nowhere."',
                          'Tom turned away.', '"Fine," she said.'])
    prompt = quotes_prompt("One", [], quotes)
    assert "Exchange Q1-Q4 (no speaker tags after Q1):" in prompt
    assert 'Q1 | before: Maya came in. | quote: "Where were you?" | after: asked Maya.' in prompt
    assert '\n  Q2: "Out."\n  Q3: "Where?"\n  Q4: "Nowhere."\n' in prompt
    assert 'Q5 | before: Tom turned away. | quote: "Fine," | after: she said.' in prompt


def test_an_exchange_without_a_lead_keeps_the_context_of_its_first_line():
    from app.services.dialogue.quotes import find_quotes
    from app.services.dialogue.step import quotes_prompt

    prompt = quotes_prompt("One", [], find_quotes(['The rain fell.', '"Yes."', '"No."']))
    assert "Exchange Q1-Q2 (no speaker tags):" in prompt
    assert '  Q1 | before: The rain fell. | quote: "Yes." | after: ' in prompt
    assert '\n  Q2: "No."' in prompt


def test_an_exchange_is_never_split_between_calls(monkeypatch):
    from app.services.dialogue import step

    monkeypatch.setattr(step, "QUOTES_PER_CALL", 4)
    batches = []

    def ask(title, known, quotes, **_):
        batches.append([q.q for q in quotes])
        return {"characters": [], "quotes": [{"q": q.q, "speaker": "narrator"} for q in quotes]}, {}

    paragraphs = ['"A," said Tom.', '"B," said Nan.', '"C," said Tom.',
                  '"D," said Nan.', '"E."', '"F."', '"G."', 'Rain.', '"H," said Tom.']
    step.cast_chapter(paragraphs, "One", "ch1", new_cast(), ask, FEMALE, MALE, lambda u, _: u)
    assert batches == [[1, 2, 3], [4, 5, 6, 7], [8]]


def test_an_exchange_longer_than_one_call_is_cut(monkeypatch):
    from app.services.dialogue import step

    monkeypatch.setattr(step, "QUOTES_PER_CALL", 3)
    batches = []

    def ask(title, known, quotes, **_):
        batches.append([q.q for q in quotes])
        return {"characters": [], "quotes": [{"q": q.q, "speaker": "narrator"} for q in quotes]}, {}

    paragraphs = ['"A," said Tom.'] + [f'"{c}."' for c in "BCDEFG"]
    step.cast_chapter(paragraphs, "One", "ch1", new_cast(), ask, FEMALE, MALE, lambda u, _: u)
    assert batches == [[1, 2, 3], [4, 5, 6], [7]]


def test_a_character_who_never_speaks_gets_no_voice():
    # Real check 2026-12-19: Claude listed Bingley, Jane and Kitty (from the guide) without a line; they took
    # three of the five female voices.
    cast = new_cast()
    apply_answer(cast, _answer([("Lizzy", "female"), ("Jane", "female"), ("Bingley", "male")], {1: "Lizzy"}),
                 _quotes(1), "ch1")
    assign_voices(cast, {"Lizzy"}, FEMALE, MALE)
    assert voice_of(cast, "Lizzy", "x") == "af_bella"
    assert cast["characters"]["Jane"]["voice"] == "" and cast["characters"]["Bingley"]["voice"] == ""
    # Jane speaks in a later chapter: she gets a voice then (and keeps her gender from before).
    apply_answer(cast, _answer([], {1: "Jane"}), _quotes(1), "ch2")
    assign_voices(cast, {"Jane"}, FEMALE, MALE)
    assert voice_of(cast, "Jane", "x") == "af_nicole"


def test_a_voice_held_by_someone_with_no_lines_left_is_freed():
    # A cast made before this fix: Kitty holds a voice with no lines. A speaker needs it more.
    from app.services.dialogue.cast import forget_chapter

    cast = new_cast()
    apply_answer(cast, _answer([("Kitty", "female")], {1: "Kitty"}), _quotes(1), "ch1")
    assign_voices(cast, {"Kitty"}, ["af_bella"], MALE)
    forget_chapter(cast, "ch1")  # ch1 cast again: Kitty does not speak after all
    apply_answer(cast, _answer([("Nan", "female")], {1: "Nan"}), _quotes(1), "ch1")
    assign_voices(cast, {"Nan"}, ["af_bella"], MALE)
    assert cast["characters"]["Kitty"]["voice"] == ""
    assert voice_of(cast, "Nan", "x") == "af_bella"


def _wish(name, gender, voice):
    return {"characters": [{"name": name, "gender": gender, "voice": voice}], "quotes": [{"q": 1, "speaker": name}]}


def test_claudes_voice_choice_is_used_when_it_fits():
    cast = new_cast()
    apply_answer(cast, _wish("Old Andrew", "male", "am_puck"), _quotes(1), "ch1")
    assign_voices(cast, {"Old Andrew"}, FEMALE, MALE)
    assert voice_of(cast, "Old Andrew", "x") == "am_puck"  # not the first free one (am_fenrir)


def test_a_voice_choice_of_the_wrong_gender_taken_or_unknown_is_not_used():
    cast = new_cast()
    apply_answer(cast, _wish("Tom", "male", "af_nicole"), _quotes(1), "ch1")
    apply_answer(cast, _wish("Nan", "female", "am_onyx"), _quotes(1), "ch1")
    apply_answer(cast, _wish("Bet", "female", "no_such_voice"), _quotes(1), "ch1")
    assign_voices(cast, {"Tom", "Nan", "Bet"}, FEMALE, MALE)
    assert voice_of(cast, "Tom", "x") in MALE
    assert {voice_of(cast, "Nan", "x"), voice_of(cast, "Bet", "x")} == set(FEMALE)
    later = new_cast()
    apply_answer(later, _wish("Tom", "male", "am_puck"), _quotes(1), "ch1")
    assign_voices(later, {"Tom"}, FEMALE, MALE)
    apply_answer(later, _wish("John", "male", "am_puck"), _quotes(1), "ch2")  # Tom has it
    assign_voices(later, {"John"}, FEMALE, MALE)
    assert voice_of(later, "John", "x") == "am_fenrir"


def test_a_voice_choice_never_changes_a_voice_already_given():
    cast = new_cast()
    apply_answer(cast, _wish("Tom", "male", "am_fenrir"), _quotes(1), "ch1")
    assign_voices(cast, {"Tom"}, FEMALE, MALE)
    apply_answer(cast, _wish("Tom", "male", "am_puck"), _quotes(1), "ch2")
    assign_voices(cast, {"Tom"}, FEMALE, MALE)
    assert voice_of(cast, "Tom", "x") == "am_fenrir"


def test_the_prompt_offers_only_free_voices_with_their_descriptions():
    from app.services.dialogue.step import quotes_prompt

    free = {"female": [{"id": "af_nicole", "sounds": "calm older lady, about 50-60"}],
            "male": [{"id": "am_puck", "sounds": "about 25-30"}]}
    prompt = quotes_prompt("One", [], [Quote(q=1, text="Hi")], free_voices=free)
    assert ('Free voices: {"female": [{"id": "af_nicole", "sounds": "calm older lady, about 50-60"}], '
            '"male": [{"id": "am_puck", "sounds": "about 25-30"}]}') in prompt
    assert "Free voices" not in quotes_prompt("One", [], [Quote(q=1, text="Hi")])


def test_cast_chapter_offers_the_free_voices_and_uses_the_choice():
    from app.services.dialogue import step

    prompts = []

    def ask(title, known, quotes, **kw):
        prompts.append(kw.get("free_voices"))
        answer = _wish("Nan", "female", "af_nicole")
        answer["quotes"] = [{"q": q.q, "speaker": "Nan"} for q in quotes]
        return answer, {}

    cast = new_cast()
    apply_answer(cast, _wish("Tom", "male", "am_fenrir"), _quotes(1), "ch0")
    assign_voices(cast, {"Tom"}, FEMALE, MALE)
    notes = {"af_bella": "young", "af_nicole": "older lady", "am_fenrir": "young man", "am_puck": "about 25-30"}
    paragraphs = ['"A," she said.', '"B," she said.', '"C," she said.', '"D," she said.', '"E," she said.']
    step.cast_chapter(paragraphs, "One", "ch1", cast, ask, FEMALE, MALE, lambda u, _: u, voice_notes=notes)
    assert prompts[0] == {"female": [{"id": "af_bella", "sounds": "young"}, {"id": "af_nicole", "sounds": "older lady"}],
                          "male": [{"id": "am_puck", "sounds": "about 25-30"}]}  # Tom's am_fenrir is taken
    assert voice_of(cast, "Nan", "x") == "af_nicole"


MALE_BLENDS = ["am_fenrir", "am_puck", "blend_am_fenrir_am_echo", "blend_am_puck_am_echo"]


def _voiced(name, voice, lines=5):
    return {name: {"gender": "male", "voice": voice, "lines": lines, "chapters": ["ch0"]}}


def test_a_blend_holding_another_speakers_voice_is_not_given_in_the_same_chapter():
    # Tom (Fenrir + Echo) and Edward (Fenrir) talk all through Prince and the Pauper ch III: they would sound alike.
    cast = new_cast()
    cast["characters"].update(_voiced("Edward", "am_fenrir"))
    apply_answer(cast, _wish("Tom", "male", "blend_am_fenrir_am_echo"), _quotes(1), "ch1")
    assign_voices(cast, {"Tom", "Edward"}, FEMALE, MALE_BLENDS)
    assert voice_of(cast, "Tom", "x") == "am_puck"  # the first free voice sharing nothing with Fenrir


def test_the_blend_is_fine_when_the_other_speaker_is_not_in_the_chapter():
    cast = new_cast()
    cast["characters"].update(_voiced("Edward", "am_fenrir"))
    apply_answer(cast, _wish("Tom", "male", "blend_am_fenrir_am_echo"), _quotes(1), "ch1")
    assign_voices(cast, {"Tom"}, FEMALE, MALE_BLENDS)
    assert voice_of(cast, "Tom", "x") == "blend_am_fenrir_am_echo"


def test_two_new_speakers_in_one_chapter_get_voices_sharing_nothing():
    cast = new_cast()
    apply_answer(cast, {"characters": [{"name": "Tom", "gender": "male", "voice": "am_puck"},
                                       {"name": "John", "gender": "male", "voice": "blend_am_puck_am_echo"}],
                        "quotes": [{"q": 1, "speaker": "Tom"}, {"q": 2, "speaker": "Tom"}, {"q": 3, "speaker": "John"}]},
                 _quotes(3), "ch1")
    assign_voices(cast, {"Tom", "John"}, FEMALE, MALE_BLENDS)
    assert voice_of(cast, "Tom", "x") == "am_puck"  # speaks most: chooses first
    assert voice_of(cast, "John", "x") == "am_fenrir"


def test_when_every_free_voice_shares_a_part_one_is_still_given():
    cast = new_cast()
    cast["characters"].update(_voiced("Edward", "am_fenrir"))
    apply_answer(cast, _wish("Tom", "male", ""), _quotes(1), "ch1")
    assign_voices(cast, {"Tom", "Edward"}, FEMALE, ["am_fenrir", "blend_am_fenrir_am_echo"])
    assert voice_of(cast, "Tom", "x") == "blend_am_fenrir_am_echo"  # better than the narrator's voice


def test_claude_is_not_offered_voices_sharing_a_part_with_a_voiced_character_of_the_chapter():
    from app.services.dialogue.step import _free_voices

    cast = new_cast()
    cast["characters"].update(_voiced("Edward Tudor", "am_fenrir"))
    cast["characters"].update(_voiced("Old Man", "am_puck"))
    notes = {v: "x" for v in MALE_BLENDS}
    offered = _free_voices(cast, [], MALE_BLENDS, notes, [{"name": "Edward Tudor", "gender": "male"}])
    # Edward is in this chapter: no Fenrir blend; the Old Man is not: Puck + Echo is offered.
    assert [v["id"] for v in offered["male"]] == ["blend_am_puck_am_echo"]


def _story():
    return ['"A," said Tom.', '"B," said Nan.', '"C," said Tom.', '"D," said Nan.', '"E," said Tom.']


def _answer_for(qs, speaker="Tom"):
    return {"characters": [{"name": "Tom", "gender": "male"}], "quotes": [{"q": q, "speaker": speaker} for q in qs]}


def test_an_answer_leaving_out_most_quotes_is_asked_again():
    # Desktop 2026-12-19: one answer gave no speaker for any of chapter III's 59 quotes and was saved as all narrator.
    from app.services.dialogue import step

    replies = [_answer_for([]), _answer_for([1, 2, 3, 4, 5])]
    calls = []

    def ask(*a, **k):
        calls.append(1)
        return replies[len(calls) - 1], {}

    who, _ = step.cast_chapter(_story(), "One", "ch1", new_cast(), ask, FEMALE, MALE, lambda u, _: u)
    assert len(calls) == 2 and set(who.values()) == {"Tom"}


def test_a_nearly_complete_answer_is_taken_without_asking_again():
    from app.services.dialogue import step

    calls = []

    def ask(*a, **k):
        calls.append(1)
        return _answer_for([1, 2, 3, 4]), {}

    who, _ = step.cast_chapter(_story(), "One", "ch1", new_cast(), ask, FEMALE, MALE, lambda u, _: u)
    assert len(calls) == 1 and who[5] == "narrator"


def test_two_answers_leaving_out_most_quotes_fail_the_step_and_change_nothing():
    import pytest

    from app.services.dialogue import step

    cast = new_cast()
    with pytest.raises(RuntimeError, match="left out"):
        step.cast_chapter(_story(), "One", "ch1", cast, lambda *a, **k: (_answer_for([1]), {}), FEMALE, MALE,
                          lambda u, _: u)
    assert cast["characters"] == {}


def test_quote_numbers_written_as_q12_are_read():
    cast = new_cast()
    who = apply_answer(cast, {"characters": [], "quotes": [{"q": "Q1", "speaker": "Tom"}, {"q": "q2", "speaker": "Nan"},
                                                           {"q": " 3 ", "speaker": "Tom"}]}, _quotes(3), "ch1")
    assert who == {1: "Tom", 2: "Nan", 3: "Tom"}


def test_a_refused_voice_choice_is_kept_to_explain_the_voice_given():
    # Desktop 2026-12-19: John Canty (about 45) got Fenrir; Claude's own choice was not saved, so nobody could tell why.
    cast = new_cast()
    cast["characters"].update(_voiced("Edward", "blend_am_puck_am_echo"))
    apply_answer(cast, _wish("John", "male", "am_puck"), _quotes(1), "ch1")
    assign_voices(cast, {"John", "Edward"}, FEMALE, MALE_BLENDS)
    assert cast["characters"]["John"]["refused_wish"] == "am_puck"
    assert voice_of(cast, "John", "x") == "am_fenrir"
