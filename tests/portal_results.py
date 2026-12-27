"""Invented search results, shaped like each portal's."""

from typing import Any


def fincaraiz(number: int = 1, **changes: Any) -> dict[str, Any]:
    sheet = {
        "bedrooms": "3",
        "bathrooms": "2",
        "garage": "",
        "floor": "4",
        "constructionYear": "1 a 8 años",
        "construction_state_name": "Usado",
    }
    sheet.update(changes.pop("sheet", {}))
    result: dict[str, Any] = {
        "id": number,
        "operation_type": {"id": 1, "name": "Venta"},
        "link": f"/apartamento-en-venta/{number}",
        "price": {"amount": 400_000_000, "hidePrice": False, "currency": {"id": 4}},
        "commonExpenses": {"amount": 300_000, "hidePrice": False},
        "m2Built": 80,
        "m2apto": 75,
        "stratum": 4,
        "technicalSheet": [{"field": k, "value": v} for k, v in sheet.items()],
        "facilities": [{"name": "Ascensor"}, {"name": "Sauna / Turco / Jacuzzi"}],
        "address": "Calle 1 # 2-3",
        "showAddress": True,
        "latitude": "4.65",
        "longitude": -74.06,
        "owner": {"name": "Inmobiliaria Ejemplo", "particular": False},
        "title": "Un apartamento",
        "description": "Texto\x00 libre",
        "images": [{"image": "https://example.test/1.jpg"}],
        "created_at": "2026-01-02",
    }
    result.update(changes)
    return result


def metrocuadrado(code: str = "M1", **changes: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "midinmueble": code,
        "link": f"/inmueble/venta/{code}",
        "mtiponegocio": "Venta y Arriendo",
        "mvalorventa": 500_000_000,
        "mvalorarriendo": 2_500_000,
        "data": {"mvaloradministracion": "400000", "mnombrevisitor": "Persona"},
        "marea": 90.0,
        "areaprivada": None,
        "mnrocuartos": "3",
        "mnrobanos": "5+",
        "mnrogarajes": "0",
        "estrato": 5,
        "mestadoinmueble": "Usado",
        "mbarrio": "CEDRITOS",
        "mzona": {"nombre": "Norte"},
        "mnombreproyecto": None,
        "localizacion": {"lat": 4.72, "lon": -74.04},
        "ubicacionaproximada": "S",
        "featured": [
            "tiempoConstruido:Remodelado",
            " nroClosets:2",
            " nroPiso:114",
            " ascensor:S",
            " matricula:000",
            " vista:Exterior",
        ],
        "comment": "Texto libre",
        "contactPhone": "PHONE-SENTINEL",
        "mgaleriainmueble": ["M1_1"],
    }
    result.update(changes)
    return result
