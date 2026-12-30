<div align="center">

# Cuadra API

**Bogotá apartment prices, listing by listing.**
The data pipeline and the free public API behind [Cuadra](https://github.com/JsNcAr/cuadra-web).

[![CI](https://github.com/JsNcAr/cuadra-api/actions/workflows/ci.yml/badge.svg)](https://github.com/JsNcAr/cuadra-api/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.15-3776ab)
![PostGIS](https://img.shields.io/badge/PostgreSQL-PostGIS-336791)
[![Code: MIT](https://img.shields.io/badge/code-MIT-blue)](LICENSE)
[![Data: CC BY-NC-SA 4.0](https://img.shields.io/badge/data-CC%20BY--NC--SA%204.0-lightgrey)](LICENSE-DATA)

![The Cuadra website: Bogotá coloured by typical monthly rent](https://raw.githubusercontent.com/JsNcAr/cuadra-web/main/docs/images/map.jpg)

</div>

Cuadra collects the apartments for sale and rent that portals advertise in
Bogotá, keeps their price history, places each one in its barrio and publishes
everything: as files, as an API and as a
[map](https://github.com/JsNcAr/cuadra-web).

**Status:** feature complete for the first version; not yet deployed, and
crawls are still started by hand. See the [roadmap](docs/ROADMAP.md).

## What is in the data

- About 66,800 adverts from Finca Raíz and Metrocuadrado (December 2026).
- Price, admin fee, area, rooms, stratum, address when published, coordinates,
  portal link and price history.
- Localidad, barrio and official stratum; distance to TransMilenio, parks and
  malls.
- Adverts of the same home grouped, unusual prices flagged and contradictions
  named.
- Price figures (median and quartiles) by city, localidad and barrio, by stratum.

Never published: names, phones, emails, descriptions, photos, property registry
or apartment numbers.

The figures are asking prices from adverts. Accuracy is only partly checked
([data quality](docs/DATA_QUALITY.md)).

## How it works

```mermaid
flowchart LR
    portals[Portals] -- crawl --> raw[(Raw archive)]
    raw -- parse, validate --> home[(Home database<br/>PostGIS)]
    layers[Open map layers] --> home
    home -- enrich, quality gate --> release[Release files]
    release -- import --> server[(Server database)]
    server --> api[API /api/v1]
    release --> downloads[Downloads]
    release --> web[Website]
```

Only a release, which holds public columns, leaves the home machine.

## Using the API

Read-only, no key, 60 requests a minute. The examples use a local server.

```sh
# Two-bedroom rentals in Chapinero up to $3,000,000
curl "http://127.0.0.1:8000/api/v1/listings?operation=rent&localidad=02&bedrooms=2&max_price=3000000"

# Typical rent per m² by stratum in that localidad
curl "http://127.0.0.1:8000/api/v1/market?level=localidad&code=02&operation=rent"
```

All endpoints and parameters: [docs/API.md](docs/API.md). For bulk use, take the
release files instead.

## Quick start

You need Python 3.15, [uv](https://docs.astral.sh/uv/) and Docker.

```sh
git clone https://github.com/JsNcAr/cuadra-api && cd cuadra-api
uv sync
cp .env.example .env      # set CUADRA_DB_PASSWORD and the two database URLs
docker compose up -d --wait
uv run pytest
```

Then build data and serve it, step by step, in [docs/PIPELINE.md](docs/PIPELINE.md).
To run it on a server: [docs/DEPLOY.md](docs/DEPLOY.md).

## Documentation

Start at the [documentation index](docs/README.md).

## Removal requests

Anyone may ask for a listing to be removed: the owner, the publisher or the
portal. Write to the address on the website's data page or in the API's
documentation. See [docs/REMOVAL.md](docs/REMOVAL.md).

## Licence and credits

- Code: [MIT](LICENSE).
- Data: [CC BY-NC-SA 4.0](LICENSE-DATA). Free to use and share with attribution
  to "Cuadra, https://github.com/JsNcAr/cuadra-api", not for commercial use, and
  adaptations keep the same licence.
- Boundaries, stratum, stations and parks: Bogotá open data, CC BY 4.0. Malls:
  the [Builker](https://github.com/builker-col) list, Apache 2.0.
- The idea grew from
  [Builker's bogota-apartments](https://github.com/builker-col/bogota-apartments).
