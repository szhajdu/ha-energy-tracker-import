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

from .const import CONF_STATISTIC_KEY, DOMAIN
from .series import Row, changed_rows

_BEGINNING = datetime(1970, 1, 1, tzinfo=dt_util.UTC)


def new_statistic_key(hass: HomeAssistant, name: str) -> str:
    """Return a readable key for the statistics of a new meter.

    Like an entity ID, it is made from the name once and does not change later.
    """
    used = {
        subentry.data.get(CONF_STATISTIC_KEY)
        for entry in hass.config_entries.async_entries(DOMAIN)
        for subentry in entry.subentries.values()
    }
    key = base = slugify(name)
    number = 1
    while key in used:
        number += 1
        key = f"{base}_{number}"
    return key


def statistic_ids(key: str) -> tuple[str, str]:
    """Return the usage and cost statistic IDs of a meter."""
    return f"{DOMAIN}:{key}_usage", f"{DOMAIN}:{key}_cost"


async def async_move_statistics(
    hass: HomeAssistant, old_key: str, new_key: str
) -> None:
    """Move the statistics of a meter to another key.

    Home Assistant can only rename the statistics of entities.
    """
    recorder = get_instance(hass)
    new_ids = dict(zip(statistic_ids(old_key), statistic_ids(new_key), strict=True))
    metadata = await recorder.async_add_executor_job(
        partial(get_metadata, hass, statistic_ids=set(new_ids))
    )
    stored = await recorder.async_add_executor_job(
        statistics_during_period,
        hass,
        _BEGINNING,
        None,
        set(new_ids),
        "hour",
        None,
        {"state", "sum"},
    )
    for old_id, rows in stored.items():
        async_add_external_statistics(
            hass,
            StatisticMetaData(
                **{**metadata[old_id][1], "statistic_id": new_ids[old_id]}
            ),
            [
                StatisticData(
                    start=dt_util.utc_from_timestamp(row["start"]),
                    state=row["state"] or 0.0,
                    sum=row["sum"] or 0.0,
                )
                for row in rows
            ],
        )
    # The recorder works through its queue in order, so the copy comes first.
    recorder.async_clear_statistics(list(new_ids))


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
