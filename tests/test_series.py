"""Tests for the calculation."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

from custom_components.energy_tracker_import.series import (
    Price,
    Row,
    Series,
    build_series,
    changed_rows,
)

BERLIN = ZoneInfo("Europe/Berlin")


@dataclass(frozen=True)
class Point:
    """A daily value."""

    date: datetime
    actual_value: float
    actual_duration: float = 86400


def day(month: int, number: int, value: float, duration: float = 86400) -> Point:
    """Return a daily value that starts at midnight in Berlin."""
    start = datetime(2026, month, number, tzinfo=BERLIN).astimezone(UTC)
    return Point(start, value, duration)


def build(
    points: Sequence[Point],
    factor: float = 1,
    prices: Sequence[Price] = (),
    time_zone: tzinfo = BERLIN,
) -> Series:
    """Build with defaults."""
    return build_series(points, factor=factor, prices=prices, time_zone=time_zone)


def test_totals_and_factor() -> None:
    result = build([day(1, 1, 2), day(1, 2, 3)], factor=11)
    assert [row.total for row in result.usage] == [22, 55]
    assert result.cost == []


def test_price_changes_on_local_date() -> None:
    prices = [Price(date(2026, 1, 2), 2.0), Price(date(2026, 1, 1), 1.0)]
    result = build([day(1, 1, 10), day(1, 2, 10)], prices=prices)
    assert [row.total for row in result.cost] == [10, 30]


def test_no_cost_before_first_price() -> None:
    prices = [Price(date(2026, 1, 2), 2.0)]
    result = build([day(1, 1, 10), day(1, 2, 10)], prices=prices)
    assert [row.total for row in result.cost] == [0, 20]


def test_unsorted_points_and_daylight_saving_time() -> None:
    result = build([day(3, 30, 1), day(3, 28, 1), day(3, 29, 1, 82800)])
    assert [row.start.hour for row in result.usage] == [23, 23, 22]
    assert [row.total for row in result.usage] == [1, 2, 3]


def test_half_hour_time_zone_starts_on_full_hour() -> None:
    zone = ZoneInfo("Asia/Kolkata")
    start = datetime(2026, 1, 1, tzinfo=zone).astimezone(UTC)
    assert build([Point(start, 1)], time_zone=zone).usage[0].start.minute == 0


def test_last_reading() -> None:
    result = build([day(1, 1, 1), day(1, 2, 0.5, 3600)])
    assert result.last_reading == datetime(2026, 1, 2, 1, tzinfo=BERLIN)


def test_empty_and_zero_duration() -> None:
    assert build([]) == Series([], [], None)
    result = build([day(1, 1, 1), day(1, 2, 0, 0)])
    assert len(result.usage) == 1
    assert result.last_reading == datetime(2026, 1, 2, tzinfo=BERLIN)


def test_changed_rows() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows = [Row(start + timedelta(days=i), float(i)) for i in range(3)]
    stored = {row.start.timestamp(): row.total for row in rows}
    assert changed_rows(stored, rows) == ([], False)
    assert changed_rows({}, rows) == (rows, False)
    stored[rows[1].start.timestamp()] = 9.0
    assert changed_rows(stored, rows) == ([rows[1]], False)
    assert changed_rows(stored, rows[:2]) == (rows[:2], True)
