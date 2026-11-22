"""The agent's rules file: sections, reload on edit, and loud failures."""
import pytest

from app.agent import rules


@pytest.fixture
def rules_file(tmp_path, monkeypatch):
    path = tmp_path / "rules.md"
    path.write_text(
        "## General\nG-text\n\n## Guide\nU-text\n\n## Find\nF-text\n\n## Fix\nX-text\n\n"
        "## Script\nS-text\n\n## Voices\nV-text\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ECHO_RULES_PATH", str(path))
    return path


def test_rules_for_includes_general_and_step(rules_file):
    text = rules.rules_for("fix")
    assert "G-text" in text and "X-text" in text
    assert "F-text" not in text and "S-text" not in text


def test_unknown_step_raises(rules_file):
    with pytest.raises(ValueError):
        rules.rules_for("dance")


def test_missing_section_names_it(rules_file):
    rules_file.write_text("## General\nG\n\n## Find\nF\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Fix"):
        rules.rules_for("fix")


def test_version_changes_when_file_changes(rules_file):
    import os

    before = rules.rules_version()
    assert len(before) == 12
    rules_file.write_text(rules_file.read_text() + "\nMore.\n", encoding="utf-8")
    stat = rules_file.stat()
    os.utime(rules_file, (stat.st_atime, stat.st_mtime + 5))
    assert rules.rules_version() != before
    assert "More." in rules.rules_for("voices")


def test_shipped_rules_have_every_section(monkeypatch):
    monkeypatch.delenv("ECHO_RULES_PATH", raising=False)
    for step in ("guide", "find", "fix", "script", "voices"):
        assert rules.rules_for(step).strip()
