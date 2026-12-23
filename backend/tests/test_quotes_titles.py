"""The words before a quote keep a name whole: the dot of "St." or "Mrs." does not end a sentence."""
import pytest

from app.services.dialogue.quotes import find_quotes


@pytest.mark.parametrize("before", ["Lord St. John said—", "Mrs. Halm would say:", "Then Mr. Bennet and Dr. Grant cried,"])
def test_a_title_does_not_cut_the_name(before):
    assert find_quotes([f'It was late. {before} "Come in, all of you."'])[0].before == before


def test_a_real_sentence_end_still_cuts():
    assert find_quotes(['He went to the first. She said, "Come in, all of you."'])[0].before == "She said,"
