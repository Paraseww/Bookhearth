"""The time listened per day, over the last 7 days."""
import datetime

import pytest

from app.accounts import AccountStore

TODAY = datetime.date(2026, 3, 2)


@pytest.fixture
def store(tmp_path):
    return AccountStore(str(tmp_path / "accounts.db"))


def _listen(store, days_ago, minutes, user="u"):
    store.add_listened(user, minutes * 60, TODAY - datetime.timedelta(days=days_ago))


def _minutes(store, user="u"):
    return store.daily_average(user, TODAY) / 60


def test_nothing_listened_yet(store):
    assert _minutes(store) == 0


def test_the_first_day_is_its_own_average(store):
    _listen(store, 0, 20)
    _listen(store, 0, 10)
    assert _minutes(store) == 30


def test_the_first_week_counts_only_its_own_days(store):
    _listen(store, 2, 60)
    _listen(store, 0, 30)
    assert _minutes(store) == 30  # three days, one of them without listening


def test_after_a_week_only_the_last_7_days_count(store):
    for days_ago, minutes in ((30, 500), (7, 500), (6, 70), (1, 35)):
        _listen(store, days_ago, minutes)
    assert _minutes(store) == 15


def test_a_long_break_brings_it_to_nothing_but_the_total_stays(store):
    _listen(store, 20, 90)
    assert _minutes(store) == 0
    assert store.get_profile("u")["listened_seconds"] == 5400


def test_time_from_before_days_were_kept_is_only_in_the_total(store):
    with store._connect() as con:
        con.execute("INSERT INTO profile (user_id, listened) VALUES ('u', 36000)")
    assert _minutes(store) == 0
    _listen(store, 0, 10)
    assert _minutes(store) == 10
    assert store.get_profile("u")["listened_seconds"] == 36600


def test_readers_are_apart_and_a_wrong_clock_does_no_harm(store):
    _listen(store, 0, 10)
    _listen(store, -3, 40, user="ahead")  # the clock was in the future then
    assert _minutes(store) == 10
    assert _minutes(store, "ahead") == 0
