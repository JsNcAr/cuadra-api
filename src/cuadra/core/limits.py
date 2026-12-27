"""Hard limits (config/quarantine.toml). A record outside them is not loaded."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from .records import ListingRecord


@dataclass(frozen=True)
class Limits:
    values: dict[str, dict[str, float]]

    def cleaned(self, record: ListingRecord) -> ListingRecord:
        """
        Blank secondary values that cannot be right. They do not reject the
        record. A private area is held to the limits of the area.
        """
        blanked: dict[str, None] = {}
        if not self._within("area_m2", record.private_area_m2):
            blanked["private_area_m2"] = None
        if not self._within("admin_fee_cop", record.admin_fee_cop):
            blanked["admin_fee_cop"] = None
        return record.model_copy(update=blanked) if blanked else record

    def _within(self, name: str, value: float | None) -> bool:
        limit = self.values.get(name, {})
        if value is None:
            return True
        return limit.get("min", value) <= value <= limit.get("max", value)

    def problems(self, record: ListingRecord) -> list[str]:
        """Why the record is rejected. Empty when it passes."""
        checked: list[tuple[str, float | None]] = [
            ("area_m2", record.area_m2),
            ("sale_price_cop", record.offers.get("sale")),
            ("rent_price_cop", record.offers.get("rent")),
            ("latitude", record.latitude),
            ("longitude", record.longitude),
        ]
        return [
            f"{name}={value} outside limits"
            for name, value in checked
            if not self._within(name, value)
        ]


def load_limits(path: Path) -> Limits:
    with path.open("rb") as file:
        return Limits(tomllib.load(file))
