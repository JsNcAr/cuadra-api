"""
Fincaraiz results.

The numeric fields send 0 both for "none" and "not given". The technical sheet
leaves a field empty when it is not given, so counts are read from the sheet.
"""

from datetime import UTC, datetime
from typing import Any

from cuadra.core.catalog import Catalog
from cuadra.core.records import BuildStatus, ListingRecord, Operation

from . import between, pesos, positive, text, whole

BASE_URL = "https://www.fincaraiz.com.co"
PESO = 4  # the currency id of COP
OPERATIONS: dict[int, Operation] = {1: "sale", 2: "rent"}
AGE_BANDS: dict[str, tuple[int, int | None]] = {
    "menor a 1 año": (0, 0),
    "1 a 8 años": (1, 8),
    "9 a 15 años": (9, 15),
    "16 a 30 años": (16, 30),
    "más de 30 años": (31, None),
}
BUILD_STATUS: dict[str, BuildStatus] = {
    "En Pozo": "off_plan",
    "En construcción": "under_construction",
    "A estrenar": "new",
    "Usado": "used",
    "Excelente estado": "used",
    "Buen estado": "used",
    "Requiere mantenimiento": "used",
}


def _date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def _names(locations: dict[str, Any], key: str) -> str | None:
    entries = locations.get(key) or []
    return text(entries[0].get("name")) if entries else None


def parse(listing: dict[str, Any], catalog: Catalog) -> ListingRecord:
    operation = OPERATIONS.get(listing["operation_type"]["id"])
    if operation is None:
        raise ValueError(f"unknown operation {listing['operation_type']}")
    price = listing.get("price") or {}
    amount = None
    if not price.get("hidePrice") and pesos(price.get("amount")) is not None:
        if (price.get("currency") or {}).get("id") != PESO:
            raise ValueError("price is not in pesos")
        amount = pesos(price.get("amount"))

    sheet = {
        entry["field"]: str(entry.get("value") or "").strip()
        for entry in listing.get("technicalSheet") or []
    }
    age = AGE_BANDS.get(sheet.get("constructionYear", ""), (None, None))
    fee = listing.get("commonExpenses") or {}
    locations = listing.get("locations") or {}
    codes = catalog.codes("fincaraiz")
    owner = listing.get("owner") or {}
    link = text(listing.get("link"))
    project = listing.get("project") or {}

    return ListingRecord(
        external_id=str(listing["id"]),
        url=BASE_URL + link if link else None,
        project_code=str(project["id"]) if project.get("id") else None,
        offers={operation: amount},
        area_m2=positive(listing.get("m2Built")) or positive(listing.get("m2")),
        private_area_m2=positive(listing.get("m2apto")),
        bedrooms=between(whole(sheet.get("bedrooms")), 0, 50),
        bathrooms=between(whole(sheet.get("bathrooms")), 1, 50),
        parking_spaces=between(whole(sheet.get("garage")), 0, 50),
        floor=between(whole(sheet.get("floor")), 1, 100),
        stratum=between(whole(listing.get("stratum")), 1, 6),
        admin_fee_cop=None if fee.get("hidePrice") else pesos(fee.get("amount")),
        age_min_years=age[0],
        age_max_years=age[1],
        build_status=BUILD_STATUS.get(sheet.get("construction_state_name", "")),
        address=text(listing.get("address")),
        address_hidden=not listing.get("showAddress", False),
        portal_zone=_names(locations, "zone"),
        portal_barrio=_names(locations, "neighbourhood"),
        latitude=positive_or_negative(listing.get("latitude")),
        longitude=positive_or_negative(listing.get("longitude")),
        amenities=frozenset(
            code
            for facility in listing.get("facilities") or []
            for code in codes.get(str(facility.get("name")), ())
        ),
        source_created_at=_date(listing.get("created_at")),
        source_updated_at=_date(listing.get("updated_at")),
        title=text(listing.get("title")),
        description=text(listing.get("description")),
        # A private seller's name is a person's name: not kept.
        publisher_name=None if owner.get("particular") else text(owner.get("name")),
        images=tuple(
            image["image"]
            for image in listing.get("images") or []
            if image.get("image")
        ),
    )


def positive_or_negative(value: Any) -> float | None:
    """A coordinate: text or number, where 0 means none."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number or None
