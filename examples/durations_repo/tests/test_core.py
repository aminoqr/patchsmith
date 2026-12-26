import pytest

from durations import format_duration, parse_duration


def test_mixed_units():
    assert format_duration(5400 + 5) == "1h30m5s"


def test_zero():
    assert format_duration(0) == "0s"


@pytest.mark.parametrize("seconds, text", [(1, "1s"), (60, "1m"), (3600, "1h"), (86400, "1d")])
def test_exactly_one_unit(seconds, text):
    assert format_duration(seconds) == text


@pytest.mark.parametrize("seconds", [59, 61, 3601, 90061])
def test_round_trip(seconds):
    assert parse_duration(format_duration(seconds)) == seconds
