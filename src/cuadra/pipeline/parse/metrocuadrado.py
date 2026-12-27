"""
Metrocuadrado results.

Contact phones, WhatsApp texts, visitor names, the property registry number and
apartment numbers are never read.
"""

from typing import Any

from cuadra.core.catalog import Catalog
from cuadra.core.records import BuildStatus, ListingRecord, Operation

from . import between, pesos, positive, text, whole
from .fincaraiz import positive_or_negative

BASE_URL = "https://www.metrocuadrado.com"
IMAGE_URL = "https://multimedia.metrocuadrado.com/{code}/{image}_p.jpg"
AGE_BANDS: dict[str, tuple[int, int | None]] = {
    "Entre 0 y 5 años": (0, 5),
    "Entre 5 y 10 años": (5, 10),
    "Entre 10 y 20 años": (10, 20),
    "Más de 20 años": (21, None),
}
BUILD_STATUS: dict[str, BuildStatus] = {"Nuevo": "new", "Usado": "used"}


def featured(listing: dict[str, Any]) -> dict[str, str]:
    pairs = (
        str(entry).strip().partition(":") for entry in listing.get("featured") or []
    )
    return {name: value.strip() for name, _, value in pairs}


def _attribute(kind: str, value: str) -> int | float | str | None:
    if kind == "integer":
        return whole(value)
    if kind == "number":
        return positive(value)
    return text(value)


def parse(listing: dict[str, Any], catalog: Catalog) -> ListingRecord:
    code = str(listing["midinmueble"])
    business = str(listing.get("mtiponegocio") or "").lower()
    offers: dict[Operation, int | None] = {}
    if "venta" in business:
        offers["sale"] = pesos(listing.get("mvalorventa"))
    if "arriendo" in business:
        offers["rent"] = pesos(listing.get("mvalorarriendo"))

    details = featured(listing)
    data = listing.get("data") or {}
    point = listing.get("localizacion") or {}
    zone = listing.get("mzona") or {}
    age = AGE_BANDS.get(details.get("tiempoConstruido", ""), (None, None))
    codes = catalog.codes("metrocuadrado")
    link = text(listing.get("link"))
    attributes = {
        attribute.key: value
        for attribute in catalog.attributes
        if attribute.featured in details
        and (value := _attribute(attribute.type, details[attribute.featured]))
        is not None
    }

    return ListingRecord(
        external_id=code,
        url=BASE_URL + link if link else None,
        project_code=text(listing.get("mnombreproyecto")),
        offers=offers,
        area_m2=positive(listing.get("marea")),
        private_area_m2=positive(listing.get("areaprivada")),
        bedrooms=between(whole(listing.get("mnrocuartos")), 0, 50),
        bathrooms=between(whole(listing.get("mnrobanos")), 1, 50),
        parking_spaces=between(whole(listing.get("mnrogarajes")), 0, 50),
        floor=between(whole(details.get("nroPiso")), 1, 100),
        stratum=between(whole(listing.get("estrato")), 1, 6),
        admin_fee_cop=pesos(data.get("mvaloradministracion")),
        age_min_years=age[0],
        age_max_years=age[1],
        build_status=BUILD_STATUS.get(str(listing.get("mestadoinmueble"))),
        is_remodelled=True if details.get("tiempoConstruido") == "Remodelado" else None,
        portal_zone=text(zone.get("nombre")),
        portal_barrio=text(listing.get("mbarrio")),
        latitude=positive_or_negative(point.get("lat")),
        longitude=positive_or_negative(point.get("lon")),
        geo_approximate=listing.get("ubicacionaproximada") == "S",
        amenities=frozenset(
            found
            for name, value in details.items()
            if value == "S"
            for found in codes.get(name, ())
        ),
        attributes=attributes,
        title=text(listing.get("title")),
        description=text(listing.get("comment")),
        images=tuple(
            IMAGE_URL.format(code=code, image=image)
            for image in listing.get("mgaleriainmueble") or []
        ),
    )
