"""Write series to the long-term statistics of Home Assistant."""

from datetime import datetime
from functools import partial

from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_metadata,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import DOMAIN
from .series import Row, changed_rows

_BEGINNING = datetime(1970, 1, 1, tzinfo=dt_util.UTC)


def statistic_ids(device_id: str) -> tuple[str, str]:
    """Return the usage and cost statistic IDs of a meter."""
    base = f"{DOMAIN}:{slugify(device_id)}"
    return f"{base}_usage", f"{base}_cost"


async def async_import_rows(
    hass: HomeAssistant,
    *,
    statistic_id: str,
    name: str,
    unit: str,
    unit_class: str | None,
    rows: list[Row],
) -> int:
    """Store rows and return how many were written.

    Only differences are written. An empty list removes the statistic.
    """
    recorder = get_instance(hass)
    metadata = await recorder.async_add_executor_job(
        partial(get_metadata, hass, statistic_ids={statistic_id})
    )
    stored = metadata.get(statistic_id)

    if not rows:
        if stored:
            recorder.async_clear_statistics([statistic_id])
        return 0

    write, clear = rows, False
    renamed = False
    if stored:
        old = stored[1]
        renamed = old["name"] != name
        if old["unit_of_measurement"] != unit:
            clear = True
        else:
            existing = await recorder.async_add_executor_job(
                statistics_during_period,
                hass,
                _BEGINNING,
                None,
                {statistic_id},
                "hour",
                None,
                {"sum"},
            )
            current = {
                row["start"]: row["sum"] or 0.0
                for row in existing.get(statistic_id, [])
            }
            write, clear = changed_rows(current, rows)

    if clear:
        recorder.async_clear_statistics([statistic_id])
    if not write and not renamed:
        return 0

    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=name,
            source=DOMAIN,
            statistic_id=statistic_id,
            unit_class=unit_class,
            unit_of_measurement=unit,
        ),
        [
            StatisticData(start=row.start, state=row.total, sum=row.total)
            for row in write
        ],
    )
    return len(write)
