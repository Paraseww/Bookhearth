"""The title bar takes the page's colour."""
import pytest

import window_bar


def test_windows_gets_the_colour_with_blue_first():
    values = window_bar.bar_values("F4ECDA")
    assert values[window_bar.CAPTION] == values[window_bar.BORDER] == 0xDAECF4


@pytest.mark.parametrize("colour, dark", [("F4ECDA", 0), ("E9DCC0", 0), ("121316", 1), ("1C1D21", 1)])
def test_the_words_and_buttons_can_be_read(colour, dark):
    values = window_bar.bar_values(colour)
    assert values[window_bar.DARK_MODE] == dark
    assert values[window_bar.TEXT] == (0xCED7DD if dark else 0x242E3A)


def test_the_colour_is_kept_for_the_next_start(tmp_path):
    assert window_bar.saved_bar(str(tmp_path)) is None
    window_bar.save_bar(str(tmp_path), "121316")
    assert window_bar.saved_bar(str(tmp_path)) == "121316"


@pytest.mark.parametrize("text", ["", "blue", "#121316", "12131", "121316 121316"])
def test_a_damaged_file_is_ignored(tmp_path, text):
    (tmp_path / "bar.txt").write_text(text, encoding="utf-8")
    assert window_bar.saved_bar(str(tmp_path)) is None
