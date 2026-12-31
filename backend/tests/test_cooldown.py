"""A board that refused is left alone for a while (scraper/_shared/cooldown.py)."""
from datetime import datetime, timedelta, timezone

import pytest

from backend.models.db import SourceCooldown
from backend.scraper._shared import cooldown as cd

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


def test_retry_after_is_honored_as_sent(test_db):
    assert cd.refused("indeed", 429, "120", NOW) == NOW + timedelta(seconds=120)
    assert cd.refused("google", 429, "Fri, 01 Jan 2027 15:00:00 GMT", NOW) == NOW + timedelta(hours=3)


def test_without_a_header_each_refusal_waits_longer_up_to_a_day(test_db):
    waits = []
    now = NOW
    for _ in range(7):
        until = cd.refused("linkedin", 429, None, now)
        waits.append((until - now).total_seconds() / 3600)
        now = until
    assert waits == [1, 2, 4, 8, 16, 24, 24]


def test_a_shorter_answer_never_shortens_the_wait(test_db):
    first = cd.refused("linkedin", 403, None, NOW)
    assert cd.refused("linkedin", 429, "5", NOW) == first


@pytest.mark.parametrize("status", [200, 404, 500, 503])
def test_other_statuses_start_none(test_db, status):
    assert cd.refused("indeed", status) is None
    assert cd.cooling() == {}


def test_cooling_names_only_boards_still_waiting(test_db):
    cd.refused("indeed", 429, "60", NOW)
    cd.refused("google", 429, "7200", NOW)
    assert set(cd.cooling(["indeed", "google", "linkedin"], NOW)) == {"indeed", "google"}
    later = cd.cooling(["indeed", "google"], NOW + timedelta(minutes=5))
    assert set(later) == {"google"} and later["google"]["reason"] == "HTTP 429"
    assert cd.cooling([], NOW) == {}
    assert cd.cooldown_text(later["google"]) == "waiting until 2027-01-01 14:00 UTC after HTTP 429"


def test_an_answer_resets_the_row_of_refusals_once_the_wait_is_over(test_db):
    past = datetime.now(timezone.utc) - timedelta(days=2)
    cd.refused("indeed", 429, None, past)
    cd.answered("indeed")
    assert test_db.query(SourceCooldown).count() == 0
    cd.refused("indeed", 429)
    cd.answered("indeed")                 # still waiting: a request already in flight must not end it
    assert "indeed" in cd.cooling()


@pytest.mark.parametrize("value,expected", [("", None), (None, None), ("soon", None), ("-5", 0), ("30", 30), ("1.5", 1.5)])
def test_retry_after_forms(value, expected):
    got = cd.parse_retry_after(value, NOW)
    assert (got.total_seconds() if got is not None else None) == expected
