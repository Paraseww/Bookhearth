"""Echo's button in the taskbar: a pinned one opens the same books."""
import window_taskbar as taskbar


def test_a_pinned_button_opens_the_same_books(tmp_path):
    folder = str(tmp_path / "My books")
    (tmp_path / "My books").mkdir()
    chosen = {"ECHO_STORAGE_DIR": folder, "ECHO_CODEX_CLI": "codex.exe"}
    taskbar.save_choices(folder, {**chosen, "ECHO_EMPTY": "", "PATH": "x"})
    command = taskbar.start_command("pythonw.exe", "desktop.py", folder)
    assert command == f'pythonw.exe desktop.py "--books={folder}"'
    environ = {}
    taskbar.take_choices([f"--books={folder}"], environ)
    assert environ == chosen


def test_a_missing_or_damaged_file_still_opens_the_right_books(tmp_path):
    for text in (None, "{", "[1]"):
        if text:
            (tmp_path / "starter.json").write_text(text, encoding="utf-8")
        environ = {}
        taskbar.take_choices([f"--books={tmp_path}"], environ)
        assert environ == {"ECHO_STORAGE_DIR": str(tmp_path)}


def test_a_normal_start_changes_nothing():
    environ = {}
    taskbar.take_choices(["--help"], environ)
    assert environ == {}


def test_a_failing_menu_never_stops_echo():
    def fails():
        raise OSError("no")

    taskbar.quietly(fails)
