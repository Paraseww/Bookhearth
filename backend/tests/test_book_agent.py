"""The book agent: a background runner preparing the open chapter and the next one."""
import json
import os
import threading

import pytest

from app.services.book_agent import ORDER, BookAgent

ALL = list(ORDER)


@pytest.fixture
def rules_file(tmp_path, monkeypatch):
    path = tmp_path / "rules.md"
    path.write_text("## General\nBe careful.\n", encoding="utf-8")
    monkeypatch.setenv("ECHO_RULES_PATH", str(path))
    return path


def _recorder(names, calls, fail=None):
    def make(name):
        def step(book_id, chapter_id):
            calls.append((chapter_id, name))
            if fail and fail.get((chapter_id, name)):
                raise RuntimeError(fail[(chapter_id, name)])

        return step

    return {n: make(n) for n in names}


def _statuses(agent, book, ch):
    return {k: v["status"] for k, v in agent.state(book, ch)["steps"].items()}


def _run(agent, book, chapters):
    agent.focus(book, chapters)
    assert agent.wait_idle(book, timeout=5)


def test_steps_run_in_order(tmp_path, rules_file):
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path))

    _run(agent, "b1", ["c1"])

    assert calls == [("c1", n) for n in ORDER]
    state = agent.state("b1", "c1")
    assert all(s == {"status": "done", "error": None} for s in state["steps"].values())
    on_disk = json.loads((tmp_path / "b1_c1.agent.json").read_text(encoding="utf-8"))
    assert on_disk == state
    assert len(state["rules_version"]) == 12


def test_unregistered_step_stops_chain(tmp_path, rules_file):
    calls = []
    agent = BookAgent(_recorder(["extract", "fix"], calls), str(tmp_path))

    _run(agent, "b1", ["c1"])

    assert calls == [("c1", "extract")]
    assert _statuses(agent, "b1", "c1") == {
        "extract": "done", "layout": "waiting", "guide": "waiting", "find": "waiting", "fix": "waiting",
        "voices": "waiting",
    }


def test_failed_step_stops_chain_and_keeps_text(tmp_path, rules_file):
    calls = []
    fail = {("c1", "fix"): "Claude usage limit reached."}
    agent = BookAgent(_recorder(ALL, calls, fail), str(tmp_path))
    text = tmp_path / "b1_c1.v1.md"
    text.write_text("extracted text", encoding="utf-8")

    _run(agent, "b1", ["c1"])

    assert calls == [("c1", "extract"), ("c1", "layout"), ("c1", "guide"), ("c1", "find"), ("c1", "fix")]
    state = agent.state("b1", "c1")
    assert state["steps"]["fix"] == {"status": "failed", "error": "Claude usage limit reached."}
    assert state["steps"]["voices"]["status"] == "waiting"
    assert state["steps"]["voices"]["status"] == "waiting"
    assert text.read_text(encoding="utf-8") == "extracted text"

    # No automatic retry: focusing again does not re-run the failed step.
    _run(agent, "b1", ["c1"])
    assert len(calls) == 5

    # retry re-runs from the failed step.
    fail.clear()
    agent.retry("b1", "c1")
    assert agent.wait_idle("b1", timeout=5)
    assert calls[5:] == [("c1", "fix"), ("c1", "voices")]
    assert set(_statuses(agent, "b1", "c1").values()) == {"done"}


def test_focus_moves_queue(tmp_path, rules_file):
    started, release = threading.Event(), threading.Event()
    calls = []

    def extract(book_id, chapter_id):
        calls.append(chapter_id)
        if chapter_id == "c1":
            started.set()
            assert release.wait(5)

    agent = BookAgent({"extract": extract}, str(tmp_path))
    agent.focus("b1", ["c1", "c2"])
    assert started.wait(5)
    agent.focus("b1", ["c5", "c6"])  # the user jumps ahead while c1 is extracting
    release.set()
    assert agent.wait_idle("b1", timeout=5)

    assert calls == ["c1", "c5", "c6"]  # c1 finished, c2 was dropped
    assert agent.state("b1", "c1")["steps"]["extract"]["status"] == "done"
    assert agent.state("b1", "c2")["steps"]["extract"]["status"] == "waiting"
    assert not (tmp_path / "b1_c2.agent.json").exists()


def test_focus_between_steps_leaves_old_chapter(tmp_path, rules_file):
    started, release = threading.Event(), threading.Event()
    calls = []

    def extract(book_id, chapter_id):
        calls.append((chapter_id, "extract"))
        if chapter_id == "c1":
            started.set()
            assert release.wait(5)

    def find(book_id, chapter_id):
        calls.append((chapter_id, "find"))

    agent = BookAgent({"extract": extract, "layout": lambda b, c: None, "guide": lambda b, c: None, "find": find}, str(tmp_path))
    agent.focus("b1", ["c1"])
    assert started.wait(5)
    agent.focus("b1", ["c3"])
    release.set()
    assert agent.wait_idle("b1", timeout=5)

    assert calls == [("c1", "extract"), ("c3", "extract"), ("c3", "find")]
    assert _statuses(agent, "b1", "c1")["find"] == "waiting"


def test_only_open_and_next_are_prepared(client, books_db, monkeypatch):
    from app.models import BookMetadata, Chapter
    from app.routers import books as books_router

    chapters = {}
    for i in range(1, 5):
        cid = f"bk_ch_{i}"
        chapters[cid] = Chapter(
            id=cid, index=i, title=f"C{i}", start_page=i, end_page=i,
            word_count=1, estimated_listening_minutes=1.0, preview_text="p",
        )
    meta = BookMetadata(book_id="bk", filename="a.pdf", title="A", total_pages=4, total_chapters=4)
    books_db["bk"] = {"metadata": meta, "chapters": chapters, "file_path": "x.pdf"}

    focused = []
    monkeypatch.setattr(books_router.book_agent, "focus", lambda book, ids: focused.append((book, ids)))

    res = client.post("/api/books/bk/chapters/bk_ch_2/agent/focus", json={})
    assert res.status_code == 200
    assert set(res.json()["steps"]) == set(ORDER)
    res = client.post("/api/books/bk/chapters/bk_ch_4/agent/focus", json={})
    assert res.status_code == 200

    assert focused == [("bk", ["bk_ch_2", "bk_ch_3"]), ("bk", ["bk_ch_4"])]

    res = client.get("/api/books/bk/chapters/bk_ch_2/agent")
    assert res.status_code == 200
    assert res.json()["steps"]["extract"] == {"status": "waiting", "error": None}


def test_only_focused_chapters_run(tmp_path, rules_file):
    calls = []
    agent = BookAgent(_recorder(["extract"], calls), str(tmp_path))
    _run(agent, "b1", ["c2", "c3"])
    assert calls == [("c2", "extract"), ("c3", "extract")]
    assert sorted(os.listdir(tmp_path)) == ["b1_c2.agent.json", "b1_c3.agent.json", "rules.md"]


def test_delete_stops_agent(client, books_db, monkeypatch, rules_file):
    from app import deps
    from app.models import BookMetadata, Chapter
    from app.routers import books as books_router

    cache = deps.docling_service.cache_dir
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def extract(book_id, chapter_id):
        calls.append((chapter_id, "extract"))
        started.set()
        assert release.wait(5)
        finished.set()

    def find(book_id, chapter_id):
        calls.append((chapter_id, "find"))

    agent = BookAgent({"extract": extract, "layout": lambda b, c: None, "guide": lambda b, c: None, "find": find}, cache)
    monkeypatch.setattr(books_router, "book_agent", agent)

    ch = Chapter(
        id="delbk_ch_1", index=1, title="C1", start_page=1, end_page=1,
        word_count=1, estimated_listening_minutes=1.0, preview_text="p",
    )
    meta = BookMetadata(book_id="delbk", filename="a.pdf", title="A", total_pages=1, total_chapters=1)
    books_db["delbk"] = {"metadata": meta, "chapters": {ch.id: ch}, "file_path": "missing.pdf"}

    agent.focus("delbk", ["delbk_ch_1", "delbk_ch_2"])
    assert started.wait(5)
    assert os.path.exists(os.path.join(cache, "delbk_delbk_ch_1.agent.json"))

    assert client.delete("/api/books/delbk").status_code == 204
    release.set()
    assert finished.wait(5)
    assert agent.wait_idle("delbk", timeout=5)

    assert calls == [("delbk_ch_1", "extract")]
    assert [n for n in os.listdir(cache) if n.startswith("delbk_")] == []


def test_rules_change_reruns_ai_steps(tmp_path, rules_file):
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path))
    _run(agent, "b1", ["c1"])
    first = agent.state("b1", "c1")["rules_version"]
    calls.clear()

    rules_file.write_text("## General\nBe very careful.\n", encoding="utf-8")
    st = os.stat(rules_file)
    os.utime(rules_file, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
    _run(agent, "b1", ["c1"])

    assert calls == [("c1", n) for n in ("guide", "find", "fix", "voices")]
    assert agent.state("b1", "c1")["rules_version"] != first

    calls.clear()
    _run(agent, "b1", ["c1"])  # once only
    assert calls == []


def test_done_steps_not_rerun(tmp_path, rules_file):
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path))
    _run(agent, "b1", ["c1"])
    calls.clear()

    _run(agent, "b1", ["c1"])
    assert calls == []

    # A fresh runner (server restart) reads the sidecar; a step left "running" counts as waiting.
    path = tmp_path / "b1_c1.agent.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["steps"]["voices"]["status"] = "running"
    path.write_text(json.dumps(data), encoding="utf-8")
    again = BookAgent(_recorder(ALL, calls), str(tmp_path))
    assert again.state("b1", "c1")["steps"]["voices"]["status"] == "waiting"
    _run(again, "b1", ["c1"])
    assert calls == [("c1", "voices")]


def test_focus_while_worker_exits_is_not_lost(tmp_path, rules_file):
    """A focus landing after the worker saw an empty queue, but before its thread ended, still runs."""
    calls = []
    agent = BookAgent(_recorder(["extract"], calls), str(tmp_path))
    hooked, refocused = [], threading.Event()

    def exiting(book_id):
        if not hooked:
            hooked.append(book_id)
            agent.focus("b1", ["c2"])  # the reader opens another chapter at this exact moment
            refocused.set()

    agent._exiting = exiting
    agent.focus("b1", ["c1"])
    assert refocused.wait(5)
    assert agent.wait_idle("b1", timeout=5)

    assert hooked == ["b1"]
    assert calls == [("c1", "extract"), ("c2", "extract")]


def test_new_finder_version_reruns_find_and_later_steps(tmp_path, rules_file, monkeypatch):
    from app.services.finding import chapter as finding_chapter
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path))
    _run(agent, "b1", ["c1"])
    assert agent.state("b1", "c1")["finder_version"] == finding_chapter.FIND_VERSION
    calls.clear()

    # A new finder rule: chapters already checked are checked again, and fixed again from the new spots.
    monkeypatch.setattr(finding_chapter, "FIND_VERSION", finding_chapter.FIND_VERSION + 1)
    _run(agent, "b1", ["c1"])
    assert calls == [("c1", n) for n in ("find", "fix", "voices")]

    calls.clear()
    _run(agent, "b1", ["c1"])  # once only
    assert calls == []


def test_each_step_runs_inside_its_usage_label(tmp_path, rules_file):
    """Claude calls made by a step are recorded for that book, chapter and step."""
    from app.services.usage_ledger import current_label

    seen = []
    steps = _recorder(ALL, [])
    steps["extract"] = lambda b, c: seen.append(current_label())
    agent = BookAgent(steps, str(tmp_path))
    _run(agent, "b1", ["c1"])
    assert seen[0] == {"book_id": "b1", "chapter_id": "c1", "task": "extract"}


def test_ai_steps_wait_for_dwell(tmp_path, rules_file):
    """Claude steps start only after the chapter has been open DWELL_S; free steps run at once."""
    import time

    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path), dwell_s=0.6)
    start = time.monotonic()
    agent.focus("b1", ["c1"])
    time.sleep(0.3)
    assert ("c1", "layout") in calls and ("c1", "guide") not in calls
    assert agent.wait_idle("b1", timeout=5)
    assert ("c1", "guide") in calls and time.monotonic() - start >= 0.6


def test_free_steps_run_at_once(tmp_path, rules_file):
    import time

    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path), dwell_s=30)
    agent.focus("b1", ["c1"])
    time.sleep(0.3)
    assert [n for _, n in calls] == ["extract", "layout"]
    assert _statuses(agent, "b1", "c1")["guide"] == "waiting"
    agent.stop("b1")


def test_leaving_before_dwell_spends_nothing(tmp_path, rules_file):
    import time

    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path), dwell_s=0.5)
    agent.focus("b1", ["c1"])
    time.sleep(0.15)
    agent.focus("b1", ["c2"])  # the reader moved on before the wait was over
    assert agent.wait_idle("b1", timeout=5)
    assert ("c1", "guide") not in calls and ("c2", "guide") in calls


def test_manual_mode_runs_no_ai_steps(tmp_path, rules_file):
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path), ai_allowed=lambda book_id: False)
    _run(agent, "b1", ["c1"])
    assert [n for _, n in calls] == ["extract", "layout"]
    assert _statuses(agent, "b1", "c1")["guide"] == "waiting"


def test_prepare_runs_ai_for_that_chapter_only(tmp_path, rules_file):
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path), ai_allowed=lambda book_id: False, dwell_s=30)
    _run(agent, "b1", ["c1", "c2"])
    agent.prepare("b1", "c1")
    assert agent.wait_idle("b1", timeout=5)
    assert ("c1", "guide") in calls and ("c2", "guide") not in calls
    assert _statuses(agent, "b1", "c1")["guide"] == "done"


def _touch(path):
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))


def test_changing_one_section_reruns_only_its_step(tmp_path, rules_file):
    """Editing the Voices rules must not make every chapter make its guide and fixes again (Claude use)."""
    rules_file.write_text("## General\nBe careful.\n\n## Guide\nSum up.\n\n## Voices\nSay who speaks.\n", encoding="utf-8")
    _touch(rules_file)
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path))
    _run(agent, "b1", ["c1"])
    calls.clear()

    rules_file.write_text("## General\nBe careful.\n\n## Guide\nSum up.\n\n## Voices\nSay who speaks, briefly.\n",
                          encoding="utf-8")
    _touch(rules_file)
    _run(agent, "b1", ["c1"])
    assert calls == [("c1", "voices")]


def test_chapter_made_before_per_step_versions_is_not_redone(tmp_path, rules_file):
    """A sidecar from before per-step versions keeps its done steps when the file changed (no Claude spent)."""
    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path))
    _run(agent, "b1", ["c1"])
    path = tmp_path / "b1_c1.agent.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("rules_versions", None)
    data["rules_version"] = "old000000000"
    path.write_text(json.dumps(data), encoding="utf-8")
    calls.clear()
    again = BookAgent(_recorder(ALL, calls), str(tmp_path))
    _run(again, "b1", ["c1"])
    assert calls == []


def test_prepare_cuts_a_running_dwell_short(tmp_path, rules_file):
    import time

    calls = []
    agent = BookAgent(_recorder(ALL, calls), str(tmp_path), dwell_s=30)
    agent.focus("b1", ["c1"])
    time.sleep(0.2)  # the worker now waits out c1's 30 s
    agent.prepare("b1", "c1")
    assert agent.wait_idle("b1", timeout=3)
    assert ("c1", "guide") in calls


def test_retry_runs_claude_steps_in_only_when_i_ask(tmp_path, rules_file):
    calls = []
    allowed = {"v": True}
    agent = BookAgent(_recorder(ALL, calls, {("c1", "guide"): "limit"}), str(tmp_path),
                      ai_allowed=lambda b: allowed["v"])
    _run(agent, "b1", ["c1"])
    assert _statuses(agent, "b1", "c1")["guide"] == "failed"
    allowed["v"] = False
    agent.steps["guide"] = lambda b, c: calls.append((c, "guide-again"))
    agent.retry("b1", "c1")
    assert agent.wait_idle("b1", timeout=3)
    assert ("c1", "guide-again") in calls
