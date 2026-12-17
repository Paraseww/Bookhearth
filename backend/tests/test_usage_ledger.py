"""Claude use by Echo, per user: every call is a line in the user's ledger; totals for today, 7 days, a book."""
import json
from datetime import datetime, timedelta, timezone

from app.services.usage_ledger import UsageLedger, label, current_label

NOW = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)
USE = {"input_tokens": 1000, "output_tokens": 200, "cache_creation_input_tokens": 300,
       "cache_read_input_tokens": 5000, "total_cost_usd": 0.02}


def test_totals_by_day_week_and_book(tmp_path):
    led = UsageLedger(str(tmp_path))
    led.record("u1", USE, book_id="b1", chapter_id="c1", task="guide", at=NOW)
    led.record("u1", USE, book_id="b2", chapter_id="c9", task="voices", at=NOW - timedelta(days=3))
    led.record("u1", USE, book_id="b1", chapter_id="c2", task="fix", at=NOW - timedelta(days=10))
    led.record("u2", USE, book_id="b1", chapter_id="c1", task="guide", at=NOW)  # someone else
    t = led.totals("u1", now=NOW, book_id="b1")
    assert t["today"] == {"calls": 1, "tokens": 1500, "cache_read": 5000}
    assert t["week"] == {"calls": 2, "tokens": 3000, "cache_read": 10000}
    assert t["book"] == {"calls": 2, "tokens": 3000, "cache_read": 10000}


def test_missing_ledger_is_zero(tmp_path):
    zero = {"calls": 0, "tokens": 0, "cache_read": 0}
    assert UsageLedger(str(tmp_path)).totals("nobody", now=NOW) == {"today": zero, "week": zero, "book": zero}


def test_bad_line_skipped(tmp_path):
    led = UsageLedger(str(tmp_path))
    led.record("u1", USE, at=NOW)
    with open(led.path("u1"), "a", encoding="utf-8") as f:
        f.write("not json\n{\"at\": \"bad\"}\n")
    assert led.totals("u1", now=NOW)["today"]["calls"] == 1


def test_line_holds_where_and_what(tmp_path):
    led = UsageLedger(str(tmp_path))
    led.record("u1", USE, book_id="b1", chapter_id="c1", task="guide", at=NOW)
    line = json.loads(open(led.path("u1"), encoding="utf-8").read())
    assert line["book_id"] == "b1" and line["chapter_id"] == "c1" and line["task"] == "guide"
    assert line["tokens"] == 1500 and line["cache_read"] == 5000 and line["at"].startswith("2026-12-17")


def test_label_names_the_calls_inside_it():
    assert current_label() == {"book_id": "", "chapter_id": "", "task": ""}
    with label("b1", "c1", "guide"):
        assert current_label() == {"book_id": "b1", "chapter_id": "c1", "task": "guide"}
    assert current_label()["task"] == ""


def test_user_id_cannot_leave_the_folder(tmp_path):
    led = UsageLedger(str(tmp_path))
    assert led.path("../x").startswith(str(tmp_path))
