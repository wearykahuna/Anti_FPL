"""The cloud job must only wake up between a deadline and its first kick-off."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from due import due

GWS = [{"gw": 18, "deadline": "2026-12-29T18:00:00+00:00"},
       {"gw": 19, "deadline": "2027-01-01T18:30:00+00:00"}, {"gw": 20, "deadline": None}]


@pytest.mark.parametrize("minutes,expected", [(-5, None), (10, None), (30, 19), (89, 19), (90, None)])
def test_window(minutes, expected):
    now = datetime(2027, 1, 1, 18, 30, tzinfo=timezone.utc) + timedelta(minutes=minutes)
    assert due(GWS, now) == expected
