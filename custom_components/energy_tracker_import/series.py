"""Turn daily values into cumulative statistics. No Home Assistant imports here."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Protocol

# Smaller differences come from rounding.
TOLERANCE = 1e-6


class DailyPoint(Protocol):
    """The parts of an Energy Tracker daily value that are used."""

    @property
    def date(self) -> datetime:
        """Start of the day."""

    @property
    def actual_value(self) -> float:
        """Usage on that day, derived from readings."""

    @property
    def actual_duration(self) -> float:
        """Seconds of the day covered by readings."""


@dataclass(frozen=True, slots=True)
class Price:
    """A price per unit that applies from a date on."""

    valid_from: date
    price: float


@dataclass(frozen=True, slots=True)
class Row:
    """A cumulative total at the hour that starts at `start`."""

    start: datetime
    total: float


@dataclass(frozen=True, slots=True)
class Series:
    """Everything derived from the daily values of one meter."""

    usage: list[Row]
    cost: list[Row]
    last_reading: datetime | None


def price_on(prices: Sequence[Price], day: date) -> float:
    """Return the price that applies on a day, 0 before the first price."""
    current = 0.0
    for price in sorted(prices, key=lambda item: item.valid_from):
        if price.valid_from > day:
            break
        current = price.price
    return current


def build_series(
    points: Iterable[DailyPoint],
    *,
    factor: float,
    prices: Sequence[Price],
    time_zone: tzinfo,
) -> Series:
    """Build cumulative usage and cost with one row per day."""
    ordered = sorted(points, key=lambda point: point.date)
    usage: list[Row] = []
    cost: list[Row] = []
    usage_total = cost_total = 0.0

    for point in ordered:
        if not point.actual_duration and not point.actual_value:
            continue
        amount = point.actual_value * factor
        day = point.date.astimezone(time_zone).date()
        # Statistics start on the full hour, some time zones do not.
        start = point.date.replace(minute=0, second=0, microsecond=0)
        usage_total += amount
        cost_total += amount * price_on(prices, day)
        usage.append(Row(start, round(usage_total, 6)))
        if prices:
            cost.append(Row(start, round(cost_total, 6)))

    last_reading = None
    if ordered:
        last = ordered[-1]
        last_reading = last.date + timedelta(seconds=last.actual_duration)
    return Series(usage, cost, last_reading)


def changed_rows(
    current: dict[float, float], wanted: Sequence[Row]
) -> tuple[list[Row], bool]:
    """Compare stored totals (by start timestamp) with the wanted rows.

    Returns the rows to write and whether stored rows have to be removed first.
    """
    starts = {row.start.timestamp() for row in wanted}
    if any(start not in starts for start in current):
        return list(wanted), True
    return [
        row
        for row in wanted
        if (stored := current.get(row.start.timestamp())) is None
        or abs(stored - row.total) > TOLERANCE
    ], False
