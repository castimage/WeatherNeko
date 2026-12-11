"""Administrative division lookup and alarm region matching."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DATA_FILE = Path(__file__).parent / "data" / "AdministrativeCoding.json"

_SUFFIXES = (
    "维吾尔自治区",
    "壮族自治区",
    "回族自治区",
    "特别行政区",
    "自治区",
    "自治州",
    "自治县",
    "自治旗",
    "地区",
    "省",
    "市",
    "区",
    "县",
    "旗",
    "盟",
)

_SPECIAL_NAMES = {
    "市辖区",
    "省直辖县级行政区划",
    "自治区直辖县级行政区划",
}


def normalize_name(name: str | None) -> str:
    """Strip common administrative suffixes for loose matching."""
    if not name:
        return ""
    text = re.sub(r"\s+", "", name)
    if text in _SPECIAL_NAMES:
        return ""
    for suffix in _SUFFIXES:
        if text.endswith(suffix) and len(text) > len(suffix):
            return text[: -len(suffix)]
    return text


def search_name_variants(query: str) -> tuple[str, ...]:
    """Return search terms for a name with optional administrative suffixes."""
    text = re.sub(r"\s+", "", query or "")
    if not text:
        return ()
    variants = [text]
    normalized = normalize_name(text)
    if len(normalized) >= 2 and normalized not in variants:
        variants.append(normalized)
    parts = re.split(
        r"(?:维吾尔自治区|壮族自治区|回族自治区|特别行政区|自治区|自治州|"
        r"自治县|自治旗|地区|省|市|区|县|旗|盟)",
        text,
    )
    tail = next((part for part in reversed(parts) if part), "")
    if len(tail) >= 2 and tail not in variants:
        variants.append(tail)
    return tuple(variants)


def digits_only(value: str | None) -> str:
    """Return the leading digit run of a code-like string."""
    if not value:
        return ""
    match = re.match(r"\d+", value)
    return match.group(0) if match else ""


@dataclass(frozen=True, slots=True)
class AdminArea:
    """One administrative division."""

    code: str
    name: str
    level: int
    parent_code: str | None
    province_code: str
    province_name: str


def alarm_matches(
    alert_code: str | None,
    user_code: str | None,
    include_subregions: bool,
) -> bool:
    """Return whether an alarm code applies to a user administrative code."""
    alert = digits_only(alert_code)
    user = digits_only(user_code)
    if not alert or not user:
        return False
    if alert == user:
        return True
    if user.startswith(alert):
        return True
    if include_subregions and alert.startswith(user):
        return True
    if alert.endswith("0000") and len(user) >= 2 and user[:2] == alert[:2]:
        return True
    if alert.endswith("00") and len(alert) >= 4 and len(user) >= 4:
        return alert[:4] == user[:4]
    return False


class AdminIndex:
    """Lookup index over the bundled province/city/county data."""

    def __init__(self, records: list[dict[str, Any]]) -> None:
        self.areas: list[AdminArea] = []
        self.by_code: dict[str, AdminArea] = {}
        self.by_name: dict[str, list[AdminArea]] = {}
        self.provinces: list[AdminArea] = []
        for record in records:
            self._walk(record, 1, None, None, None)

    def _walk(
        self,
        node: dict[str, Any],
        level: int,
        parent_code: str | None,
        province_code: str | None,
        province_name: str | None,
    ) -> None:
        code = str(node.get("code") or "")
        name = str(node.get("name") or "")
        if not code or not name:
            return
        if level == 1:
            province_code = code
            province_name = name
        assert province_code is not None
        assert province_name is not None
        area = AdminArea(
            code=code,
            name=name,
            level=level,
            parent_code=parent_code,
            province_code=province_code,
            province_name=province_name,
        )
        self.areas.append(area)
        self.by_code[code] = area
        self.by_name.setdefault(normalize_name(name), []).append(area)
        if level == 1:
            self.provinces.append(area)
        for child in node.get("childs") or []:
            self._walk(child, level + 1, code, province_code, province_name)

    @classmethod
    def from_path(cls, path: Path) -> AdminIndex:
        """Load a pruned administrative database."""
        with path.open(encoding="utf-8") as handle:
            records = json.load(handle)
        return cls(records)

    def lookup(self, city: str | None, province: str | None) -> AdminArea | None:
        """Resolve a weather city name and province to an administrative area."""
        city_norm = normalize_name(city)
        province_norm = normalize_name(province)

        province_areas: list[AdminArea] = []
        if province_norm:
            for area in self.provinces:
                area_norm = normalize_name(area.name)
                if (
                    area_norm == province_norm
                    or province_norm in area_norm
                    or area_norm in province_norm
                ):
                    province_areas.append(area)
        if not province_areas:
            province_areas = self.provinces

        matches: list[AdminArea] = []
        if city_norm:
            for area in province_areas:
                for child in self.areas:
                    if child.province_code != area.code:
                        continue
                    if normalize_name(child.name) == city_norm:
                        matches.append(child)
        if matches:
            matches.sort(key=lambda item: (item.level, len(item.name)), reverse=True)
            return matches[0]

        for area in province_areas:
            if normalize_name(area.name) == city_norm:
                return area
        if not city_norm and province_areas:
            return province_areas[0]
        return None

    def resolve_region(self, region_name: str | None) -> AdminArea | None:
        """Find the most specific administrative area contained in a region name."""
        if not region_name:
            return None
        best: AdminArea | None = None
        best_score: tuple[int, int, int] = (-1, -1, -1)
        for area in self.areas:
            if area.name not in region_name:
                continue
            score = (
                area.level,
                1 if area.province_name and area.province_name in region_name else 0,
                len(area.name),
            )
            if score > best_score:
                best = area
                best_score = score
        return best


_INDEX: AdminIndex | None = None


async def async_get_admin_index(hass: HomeAssistant) -> AdminIndex:
    """Load and cache the administrative index."""
    global _INDEX
    if _INDEX is None:
        _INDEX = await hass.async_add_executor_job(AdminIndex.from_path, DATA_FILE)
    return _INDEX
