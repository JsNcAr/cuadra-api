# Architecture: pipeline and API

Status: built, 2026-12-30. Decisions and their reasons are in [adr/](adr/); the
website is described in
[cuadra-web](https://github.com/JsNcAr/cuadra-web/blob/main/docs/ARCHITECTURE.md).

## Goals

- Collect Bogotá apartment listings for sale and rent, and keep their history.
- Publish **listing-level data** and aggregates through a free API, bulk files
  and a website.
- A broken crawler must never take the public site down or publish bad data.

Not goals: user accounts, other cities, real-time data, a job cluster.

## Shape

```mermaid
flowchart TB
    subgraph home[Home machine, private]
        portals[Fincaraiz, Metrocuadrado] -- crawl --> raw[(Raw archive)]
        raw -- parse, validate --> db[(PostgreSQL + PostGIS)]
        db -- enrich, check, build --> release[Release: public columns only]
    end
    subgraph server[Server, public, behind Caddy]
        sdb[(PostgreSQL, one release)] --> api[FastAPI /api/v1]
        files[Release files]
    end
    release -- copy --> files
    files -- import --> sdb
```

The only thing that crosses to the server is a release. Private data (raw pages
and publisher details) never leaves home, so a compromised server or a bug in the
API cannot expose it.

## Code

```
src/cuadra/
  core/       record schema, catalog, limits, release names, address cleaning
  pipeline/   collect, parse, db, geo, quality, release, command line
  api/        FastAPI app, queries, models, rate limit, release import
config/       rules that can be changed without code
migrations/   Alembic, the home database
deploy/       Caddy and systemd templates
openapi.json  the contract, checked in CI
tests/        with a fake portal and invented results
```

- `api` and `pipeline` both import `core` and never each other
  (`tests/test_boundaries.py`).
- The server installs the `api` group only, so it never has the crawler; CI
  checks it.

## Pipeline

```mermaid
sequenceDiagram
    participant P as Portal
    participant C as Crawler
    participant A as Raw archive
    participant D as Home database
    participant R as Release
    C->>P: search pages, 1 request a second
    P-->>C: results
    C->>A: save before parsing
    A->>D: load: parse, validate, quarantine
    D->>D: enrich: zones, distances, flags, matching
    D->>R: build, if the quality gate passes
```

| Step | What matters |
|---|---|
| Collect | Scrapy with plain requests. A parser fix can reprocess old weeks from the archive. Terms and robots.txt are recorded in [DATA_SOURCES.md](DATA_SOURCES.md) |
| Validate | One record schema; impossible values are quarantined with the reason |
| History | A price observation per listing and crawl. Inactive after missing from 2 complete crawls in a row; partial or failed crawls mark nothing |
| Enrich | Spatial joins in PostGIS: localidad, barrio, block stratum, distance to TransMilenio, parks, malls |
| Quality | Flags, contradictions and property matching ([DATA_QUALITY.md](DATA_QUALITY.md)) |

"First seen" and "last seen" are by this project, so time on the market is a
lower bound for listings that already existed at the first crawl.

The home database's tables are in [DATA_MODEL.md](DATA_MODEL.md). Prices are
integers in COP; timestamps are UTC.

## Public data

### Listing fields

| Published, in the API and bulk files alike | Never published |
|---|---|
| project ID, property ID | publisher or agent name, phone, email |
| source portal name, portal listing URL | free-text title and description |
| operation, type, price, admin fee | photos and photo URLs |
| area, rooms, bathrooms, parking, age band, stratum | raw responses |
| amenity flags from a fixed list | |
| address as the portal gives it, when present | |
| exact coordinates, localidad, barrio | |
| distances | |
| names of fields the sources disagree about | |
| first seen, last seen, price history | |

- Publishing uses an allow-list: a new column is private until added to it.
- Amenities are mapped to the fixed list, so no free text passes through.
- Barrio and distances are computed from the exact point.
- Addresses are often missing: the field is optional.
- Releases are never committed to the public repository.
- Offer a contact address for removal requests, and keep a suppression list that
  every release applies.

**Accepted risk** (decided 2026-12-27). Republishing listings with addresses,
links and exact coordinates may breach the portals' terms. The project is a
portfolio piece, and its owner will take it down if a company asks. Copies that
others have already made stay out of reach. This is not legal advice; Colombian data protection
law (Ley 1581 of 2012) is the thing to check for anything about a person.

### Releases

Monthly and immutable, named `bogota-YYYY-MM`; corrections add `-r2`.

```
listings.parquet            one row per listing
price_history.parquet       price changes
market_city.csv / .parquet  figures by operation and stratum
market_localidad.csv / .parquet
market_barrio.csv / .parquet
zones_barrios.geojson       boundaries with figures, for the price map
zones_localidades.geojson
map_rent.json / map_sale.json   what the website filters (MAP_FILE.md)
links_{rent,sale}_N.json    identifiers and portal links, in the same order
metadata.json               counts, source mix, dropped rows, crawl dates, checksums
```

Each market file carries the figures of earlier releases too, which is the
series over time (FR-35). Addresses are published without the numbers of one
home (apartment, garage, storage room) and without phones, emails or links.
The cleaning is pattern matching (`core/scrub.py`), so an unusual wording can get
through.

A release is **blocked** until a person overrides it, with a reason, when:

- a source has no full crawl in the last 35 days;

or, against the previous release:

- a source's active listings fall by more than 30%;
- a field's empty rate rises by more than 10 points;
- a city median moves by more than 15%;
- the share of flagged listings rises by more than 2 points.

These are starting values, in [config/release.toml](../config/release.toml).
Aggregates with fewer than 10 properties are left blank.

Removal requests are kept in `data/suppression.csv`, so a rebuilt database keeps
them. Every release leaves those listings out.

## API

FastAPI over PostgreSQL, with no ORM. The import creates a new schema from
[schema.sql](../src/cuadra/api/schema.sql), fills it and swaps it in one
transaction, so readers never see half a release and the server needs no
migrations.

- Read-only, no key, rate limited per client IP; uvicorn trusts the forwarded
  address from the local proxy only.
- Keyset pagination with a capped page size.
- `ETag` and `Cache-Control`; data only changes on import.

Endpoints and behaviour: [API.md](API.md).

## Price map

Areas are coloured by median price, not by a point heat map, which would show
where adverts are concentrated rather than where prices are high. Areas without
enough homes are shown as such. Barrios are the catastral sectors, from IDECA.

## Not done yet

| What | Note |
|---|---|
| Scheduled crawls and failure notices | Started by hand for now (FR-03, NFR-07) |
| Backup of the home database and raw archive off the machine | History cannot be crawled again (NFR-06) |
| First deployment | Templates are ready ([DEPLOY.md](DEPLOY.md)) |

## Licences

- Code: MIT.
- Data this project collects and derives: CC BY-NC-SA 4.0
  ([LICENSE-DATA](../LICENSE-DATA)), so it stays free. It cannot grant rights
  that belong to the portals. Each release names the licence in its metadata,
  and so does the API documentation.
- If releases include the original project's datasets, attribute Builker (same
  licence). Copying original code carries those terms.
- Map and layer sources: each attribution is on the website's data page.
