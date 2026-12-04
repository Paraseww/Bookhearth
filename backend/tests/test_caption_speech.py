"""Captions are written in italics (*Figure 1.2 ...*); the narrator never reads the asterisks."""
from app.services.tts_service import TTSService


def test_caption_asterisks_are_not_spoken():
    out = TTSService.strip_markdown("Text before.\n\n*Figure 1.2 The state vector of the coin.*\n\nText after.")
    assert "*" not in out and "Figure 1.2 The state vector of the coin." in out


def test_bold_still_stripped_and_lone_stars_kept():
    assert TTSService.strip_markdown("**Notes**") == "Notes"
    assert TTSService.strip_markdown("Rated 5 * 3 = 15 points") == "Rated 5 * 3 = 15 points"
