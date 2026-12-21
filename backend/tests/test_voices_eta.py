"""How long until the character voices are ready: a rough, honest estimate shown while the reader waits
(user, 2026-12-21: "two more minutes to go, be patient")."""
from app.services.book_agent import BookAgent
from app.services.voices_eta import estimate_voices_wait

ALL_WAITING = {s: "waiting" for s in ("extract", "layout", "guide", "find", "fix", "voices")}


def test_a_short_chapter_with_nothing_done():
    # 10 s of the open-chapter wait left + guide (1 part, 9 s) + fix (6 s) + voices (10 s) + first audio (4 s)
    assert estimate_voices_wait(ALL_WAITING, words=2000, dwell_left=10) == 39


def test_a_long_chapter_reads_in_parts():
    # 17,000 words: guide in 6 parts (54 s) + joining them (8 s); voices 10 s + 5 s per 5,000 words past the first
    assert estimate_voices_wait(ALL_WAITING, words=17000, dwell_left=0) == 54 + 8 + 6 + (10 + 15) + 4


def test_done_steps_cost_nothing():
    steps = dict(ALL_WAITING, guide="done", fix="done")
    assert estimate_voices_wait(steps, words=2000, dwell_left=0) == 10 + 4


def test_a_running_step_counts_as_half_done():
    steps = dict(ALL_WAITING, guide="done", fix="done", voices="running")
    assert estimate_voices_wait(steps, words=2000, dwell_left=0) == 5 + 4


def test_never_more_than_the_longest_wait():
    assert estimate_voices_wait(ALL_WAITING, words=200000, dwell_left=30) == 180


def test_the_open_chapter_wait_counts_down(tmp_path):
    agent = BookAgent(steps={}, storage_dir=str(tmp_path), dwell_s=30.0)
    assert agent.dwell_left("b", "b_ch_1") == 30.0  # not open yet: the whole wait
    agent._opened["b"] = ("b_ch_1", 0.0)
    assert agent.dwell_left("b", "b_ch_1") == 0.0  # opened long ago
    agent._asked.add(("b", "b_ch_2"))
    assert agent.dwell_left("b", "b_ch_2") == 0.0  # the reader asked: no wait
