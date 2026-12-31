"""Automation-friendly summaries of the active weather alarms."""

from __future__ import annotations

from .const import ALARM_LEVEL_NAMES, ALARM_LEVEL_RANK
from .models import Alarm


def highest_alarm(alarms: tuple[Alarm, ...]) -> Alarm | None:
    """Return the most severe active alarm."""
    if not alarms:
        return None
    return max(
        alarms,
        key=lambda item: ALARM_LEVEL_RANK.get(item.level_code or "", -1),
    )


def alarm_summary_attributes(alarms: tuple[Alarm, ...]) -> dict[str, object]:
    """Return stable attributes shared by the alarm binary sensor and count sensor."""
    level_counts = dict.fromkeys(ALARM_LEVEL_NAMES.values(), 0)
    for item in alarms:
        name = item.level_name or ALARM_LEVEL_NAMES.get(item.level_code or "")
        if name in level_counts:
            level_counts[name] += 1

    if not alarms:
        return {"alarm_count": 0, "level_counts": level_counts}

    highest = highest_alarm(alarms)
    if highest is None:
        return {"alarm_count": 0, "level_counts": level_counts}
    types = sorted({item.type_name for item in alarms if item.type_name})
    return {
        "alarm_count": len(alarms),
        "highest_level": highest.level_name,
        "highest_level_code": highest.level_code,
        "level_counts": level_counts,
        "alarm_types": types,
        "alarm_titles": [item.title for item in alarms],
        "alarms": [
            {
                "id": item.identifier,
                "title": item.title,
                "type": item.type_name,
                "level": item.level_name,
                "level_code": item.level_code,
                "region": item.region_name,
                "issued_at": (item.issued_at.isoformat() if item.issued_at else None),
                "expires_at": (
                    item.expires_at.isoformat() if item.expires_at else None
                ),
                "content": item.content,
                "url": item.url,
            }
            for item in alarms
        ],
    }
