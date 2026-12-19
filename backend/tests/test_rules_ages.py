"""Character ages in the rules (user, 2026-12-19: John Canty, "grown man", got a 30-40 voice; he is Tom's father)."""
from app.agent.rules import rules_for


def test_guide_asks_for_every_characters_age_in_years():
    guide = rules_for("guide")
    assert "age in years" in guide
    assert "never just" in guide  # not "grown man" or "old" alone


def test_voices_match_the_age_first():
    voices = rules_for("voices")
    assert "age first" in voices
