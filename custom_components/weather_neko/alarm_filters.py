"""Alarm level and type filtering."""

from __future__ import annotations

import re

from .const import ALARM_LEVEL_NAMES, DEFAULT_ALARM_LEVELS
from .models import Alarm

_TYPE_SPLIT = re.compile(r"[,，;；\n]+")


def normalize_alarm_levels(value: object) -> tuple[str, ...]:
    """Return selected level codes in canonical order."""
    if value is None:
        return DEFAULT_ALARM_LEVELS
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple, set, frozenset)):
        values = [str(item) for item in value]
    else:
        values = [str(value)]
    selected = set(values)
    return tuple(code for code in ALARM_LEVEL_NAMES if code in selected)


def normalize_alarm_types(value: object) -> tuple[str, ...]:
    """Return trimmed type terms, preserving order and dropping duplicates."""
    if value is None:
        return ()
    if isinstance(value, str):
        text = value
    elif isinstance(value, (list, tuple, set, frozenset)):
        text = "，".join(str(item) for item in value)
    else:
        text = str(value)
    terms: list[str] = []
    for term in _TYPE_SPLIT.split(text):
        term = term.strip()
        if term and term not in terms:
            terms.append(term)
    return tuple(terms)


def alarm_matches_filter(
    alarm: Alarm,
    levels: tuple[str, ...],
    types: tuple[str, ...],
) -> bool:
    """Return whether an alarm is selected by level and type filters."""
    if not levels:
        return False

    level_code = alarm.level_code
    if level_code is None:
        level_code = next(
            (
                code
                for code, name in ALARM_LEVEL_NAMES.items()
                if name == alarm.level_name
            ),
            None,
        )
    if level_code not in levels:
        return False

    if not types:
        return True

    haystack = f"{alarm.type_name or ''} {alarm.title or ''}".casefold()
    return any(term.casefold() in haystack for term in types)
