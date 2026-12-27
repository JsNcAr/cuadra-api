"""The editable rule files in config/ parse and are consistent."""

import tomllib
from pathlib import Path
from typing import Any

CONFIG = Path(__file__).resolve().parent.parent / "config"


def load(name: str) -> dict[str, Any]:
    with (CONFIG / name).open("rb") as file:
        return tomllib.load(file)


def test_quarantine_limits_are_ordered() -> None:
    limits = load("quarantine.toml")
    assert set(limits) == {
        "area_m2",
        "admin_fee_cop",
        "sale_price_cop",
        "rent_price_cop",
        "latitude",
        "longitude",
    }
    for field, limit in limits.items():
        assert set(limit) <= {"min", "max"}, field
        assert limit.get("min", limit["max"] - 1) < limit["max"], field


def test_outlier_rules_are_complete_and_ordered() -> None:
    rules = load("outliers.toml")
    assert rules["version"]
    ranges = rules["price_m2_range"]
    assert ranges["sale_min"] < ranges["sale_max"]
    assert ranges["rent_min"] < ranges["rent_max"]
    assert rules["price_m2_outlier"]["min_group_size"] > 1
    assert rules["price_m2_outlier"]["max_score"] > 0
