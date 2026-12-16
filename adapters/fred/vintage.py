from __future__ import annotations

from datetime import date
from typing import Any


def filter_macro_point_in_time(
    observations: list[dict[str, Any]],
    decision_date: date,
) -> list[dict[str, Any]]:
    """
    Filters macro observations so a historical decision on `decision_date` only sees
    vintages where `vintage_date <= decision_date` and `observation_date <= decision_date`,
    selecting the latest vintage available as of `decision_date` for each `observation_date`.
    """
    eligible = [
        obs
        for obs in observations
        if obs["observation_date"] <= decision_date and obs["vintage_date"] <= decision_date
    ]
    latest_by_obs_date: dict[date, dict[str, Any]] = {}
    for obs in sorted(eligible, key=lambda x: (x["observation_date"], x["vintage_date"])):
        latest_by_obs_date[obs["observation_date"]] = obs
    return list(latest_by_obs_date.values())
