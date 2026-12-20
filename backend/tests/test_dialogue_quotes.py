"""Quotes in narration paragraphs (straight quotes: speech preparation makes every quote mark straight)."""
from app.services.dialogue.quotes import find_quotes


def _texts(paras):
    return [q.text for q in find_quotes(paras)]


def test_finds_quotes_in_a_paragraph():
    paras = ['"Yes," he said, "I will go."', 'Nobody spoke.']
    qs = find_quotes(paras)
    assert [q.q for q in qs] == [1, 2]
    assert [q.text for q in qs] == ["Yes,", "I will go."]
    assert qs[0].spans == [(0, 0, 6)] and paras[0][0:6] == '"Yes,"'
    assert paras[0][slice(*qs[1].spans[0][1:])] == '"I will go."'


def test_quote_spanning_paragraphs_is_one_quote():
    # The usual print rule: a speech over several paragraphs opens each one with a quote mark and closes only the last.
    paras = ['"It was a long time ago.', '"And then the king came," said Tom.']
    qs = find_quotes(paras)
    assert len(qs) == 1
    assert [s[0] for s in qs[0].spans] == [0, 1]
    assert qs[0].text == "It was a long time ago. And then the king came,"


def test_apostrophes_and_nested_quotes():
    paras = ['"Tom\'s here, and the boys\' dog," she said. "He told me \'run\' twice."', "It's the 'tis o' the day."]
    assert _texts(paras) == ["Tom's here, and the boys' dog,", "He told me 'run' twice."]


def test_single_quote_dialogue_when_the_chapter_has_no_double_quotes():
    paras = ["'Good morning,' said Mr. Bennet. 'Is it?'", "Tom's dog didn't bark."]
    assert _texts(paras) == ["Good morning,", "Is it?"]


def test_unclosed_quote_ends_at_its_paragraph():
    paras = ['"I never closed this', 'Then the narrator goes on.', '"Hello," he said.']
    qs = find_quotes(paras)
    assert [(q.text, [s[0] for s in q.spans]) for q in qs] == [("I never closed this", [0]), ("Hello,", [2])]


def test_context_before_and_after():
    paras = ["The guard turned. " + "x" * 300, 'Tom looked up. "Let me in!" cried the boy at the gate.']
    q = find_quotes(paras)[0]
    assert q.before == "Tom looked up."
    assert q.after.startswith("cried the boy")
    assert len(q.after) <= 120
    first = find_quotes(['"Hi."'])[0]
    assert first.before == "" and first.after == ""


def test_before_is_previous_paragraph_tail_max_200():
    paras = ["a " * 300 + "end of it.", '"Who goes there?"']
    q = find_quotes(paras)[0]
    assert q.before.endswith("end of it.") and len(q.before) <= 200


def test_plural_owner_inside_single_quotes():
    assert _texts(["'The boys' dog barked,' said Tom."]) == ["The boys' dog barked,"]


def test_quote_opening_right_after_a_colon_or_semicolon():
    paras = ['He said:"No more." Then she answered;"Fine."']
    assert _texts(paras) == ["No more.", "Fine."]


def test_one_stray_double_quote_does_not_flip_a_single_quote_book():
    # One '"' (an inch mark, a typo) in a chapter printed with single quotes: the dialogue is still found.
    paras = ["'Good morning,' said Mr. Bennet. 'Is it?'", 'The board was 5" wide.', "'It is,' she said."]
    assert _texts(paras) == ["Good morning,", "Is it?", "It is,"]


def test_double_quote_books_keep_double_quotes():
    paras = ['"Yes," he said. "She told me \'run\' twice."', '"No," said Tom.']
    assert _texts(paras) == ["Yes,", "She told me 'run' twice.", "No,"]


def test_old_short_forms_never_open_a_single_quote():
    paras = ["'Twas a cold night. 'Tis true, he thought.", "'Come in,' said the old man."]
    assert _texts(paras) == ["Come in,"]


EXCHANGE = ['Maya came in. "Where were you?" asked Maya.', '"Out."', '"Where?"', '"Nowhere."',
            'Tom turned away.', '"Fine," she said.']


def test_a_quote_with_narration_in_its_paragraph_is_tagged():
    quotes = find_quotes(EXCHANGE)
    assert [q.tagged for q in quotes] == [True, False, False, False, True]
    # Two quotes and no narration in one paragraph: neither is tagged.
    assert [q.tagged for q in find_quotes(['"Yes." "No."'])] == [False, False]


def test_untagged_run_becomes_one_exchange_led_by_the_last_tagged_line():
    from app.services.dialogue.quotes import exchanges

    units = exchanges(find_quotes(EXCHANGE))
    assert [[q.q for q in u] for u in units] == [[1, 2, 3, 4], [5]]


def test_narration_between_quotes_ends_the_exchange_and_no_lead_without_a_tag():
    from app.services.dialogue.quotes import exchanges

    paragraphs = ['"Hi," said Tom.', 'The rain fell.', '"Yes."', '"No."', '"Why?"', 'Silence.', '"Ok."']
    units = exchanges(find_quotes(paragraphs))
    # Q1 is tagged but not next to the run (narration between): the run has no lead; a lone untagged quote stays alone.
    assert [[q.q for q in u] for u in units] == [[1], [2, 3, 4], [5]]


# ---------------------------------------------------------------- single quotes, edge cases (2026-12-20)
def test_dropped_g_does_not_close_a_single_quote():
    # 'goin'' is "going" with the g left out (dialect): the speech goes on to "home,".
    paras = ["'I'm goin' home,' said Jem. 'Nothin' to do here.'"]
    assert _texts(paras) == ["I'm goin' home,", "Nothin' to do here."]


def test_dropped_letters_in_short_words_do_not_close():
    paras = ["'Bread an' butter,' said the cook. 'A cup o' tea.'"]
    assert _texts(paras) == ["Bread an' butter,", "A cup o' tea."]


def test_a_decade_does_not_close_a_single_quote():
    paras = ["'Back in the '90s,' he said, 'we danced.'"]
    assert _texts(paras) == ["Back in the '90s,", "we danced."]


def test_plural_owner_before_the_comma_keeps_the_comma():
    paras = ["'I took it from the Joneses',' said Tom."]
    assert _texts(paras) == ["I took it from the Joneses',"]


def test_double_quotes_inside_single_quote_speech():
    # A British book: speech in single quotes, a quote inside it in double quotes. The chapter is single-quote.
    paras = ["'He told me \"stop\" and left,' said Ann."]
    assert _texts(paras) == ['He told me "stop" and left,']


def test_single_quotes_inside_double_quote_speech_still_double():
    paras = ['"He told me \'stop\' and left," said Ann.']
    assert _texts(paras) == ["He told me 'stop' and left,"]


def test_a_real_close_before_a_lowercase_word_still_closes():
    # A close with no comma before the tag: "...tired' she said" is still the end of the speech.
    paras = ["'I am so tired' she said, 'and cold.'"]
    assert _texts(paras) == ["I am so tired", "and cold."]


def test_a_name_ending_in_in_still_closes():
    paras = ["'I saw Robin' she said, 'and Kevin.'"]
    assert _texts(paras) == ["I saw Robin", "and Kevin."]


def test_a_speech_starting_with_an_old_short_form():
    # Printed "''Tis a pity!'"; speech preparation makes the two marks one. The speech closes later: it opens.
    paras = ["'Tis a pity, 'tis a pity!' said the king. 'Come.'"]
    assert _texts(paras) == ["Tis a pity, 'tis a pity!", "Come."]


def test_speech_going_on_after_a_semicolon_or_a_dash():
    paras = ["'Peace,' said he; 'trouble not thyself.'", "'Go,' said he\u2014'and quickly.'"]
    assert _texts(paras) == ["Peace,", "trouble not thyself.", "Go,", "and quickly."]


def test_dropped_letters_before_a_capital_do_not_close():
    paras = ["'I thank thee, an' I may be so bold.' said Tom."]
    assert _texts(paras) == ["I thank thee, an' I may be so bold."]


def test_plural_owner_before_a_capital_does_not_close():
    paras = ["'It is the ancient Grey Friars' Church, which the king gave,' said Edward."]
    assert _texts(paras) == ["It is the ancient Grey Friars' Church, which the king gave,"]
