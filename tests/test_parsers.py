"""Each portal's result becomes the one record shape."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from cuadra.core.catalog import load_catalog
from cuadra.core.limits import load_limits
from cuadra.core.records import ListingRecord
from cuadra.pipeline.parse import fincaraiz, metrocuadrado

from . import portal_results as results

CONFIG = Path(__file__).resolve().parent.parent / "config"
CATALOG = load_catalog(CONFIG / "catalog.toml")
LIMITS = load_limits(CONFIG / "quarantine.toml")


def test_fincaraiz_reads_counts_from_the_sheet() -> None:
    record = fincaraiz.parse(results.fincaraiz(garage=0, bathrooms=0), CATALOG)
    assert record.offers == {"sale": 400_000_000}
    assert (record.bedrooms, record.bathrooms, record.floor) == (3, 2, 4)
    # Empty on the sheet: not given, whatever the number says.
    assert record.parking_spaces is None
    assert (record.area_m2, record.private_area_m2) == (80, 75)
    assert (record.age_min_years, record.age_max_years) == (1, 8)
    assert record.amenities == {"elevator", "sauna", "jacuzzi"}
    assert record.description == "Texto libre"
    assert record.publisher_name == "Inmobiliaria Ejemplo"


def test_fincaraiz_hidden_values_and_private_sellers() -> None:
    record = fincaraiz.parse(
        results.fincaraiz(
            price={"amount": 1, "hidePrice": True},
            showAddress=False,
            owner={"name": "Persona", "particular": True},
            stratum=110,
        ),
        CATALOG,
    )
    assert record.offers == {"sale": None}
    assert record.address_hidden
    assert record.publisher_name is None
    assert record.stratum is None


def test_fincaraiz_rejects_another_currency() -> None:
    other = {"amount": 100_000, "currency": {"id": 2}}
    with pytest.raises(ValueError, match="pesos"):
        fincaraiz.parse(results.fincaraiz(price=other), CATALOG)


def test_metrocuadrado_reads_both_offers_and_no_personal_data() -> None:
    record = metrocuadrado.parse(results.metrocuadrado(), CATALOG)
    assert record.offers == {"sale": 500_000_000, "rent": 2_500_000}
    assert record.parking_spaces == 0
    assert record.bathrooms is None  # "5+"
    assert record.floor is None  # 114 is an apartment number
    assert record.is_remodelled and record.age_min_years is None
    assert record.geo_approximate
    assert record.attributes == {"closets": 2, "view": "Exterior"}
    assert record.amenities == {"elevator"}
    dumped = record.model_dump_json()
    assert "PHONE-SENTINEL" not in dumped and "Persona" not in dumped


def test_a_record_has_one_typed_value_per_field() -> None:
    base = {"external_id": "1", "offers": {"sale": 1}}
    wrong: tuple[dict[str, object], ...] = (
        {"bedrooms": "3"},
        {"area_m2": [80.0]},
        {"extra": 1},
        {"offers": {}},
    )
    for bad in wrong:
        with pytest.raises(ValidationError):
            ListingRecord.model_validate({**base, **bad})


def test_limits_reject_or_blank() -> None:
    record = metrocuadrado.parse(
        results.metrocuadrado(
            mvalorventa=10_000_000,
            areaprivada=5_000_000.0,
            data={"mvaloradministracion": "900000000"},
        ),
        CATALOG,
    )
    assert LIMITS.problems(record) == ["sale_price_cop=10000000 outside limits"]
    cleaned = LIMITS.cleaned(record)
    assert cleaned.private_area_m2 is None and cleaned.admin_fee_cop is None
