# Cuadra: architecture

Status: proposal, 2026-12-27. Nothing described here is built yet.

## Goals

- Collect Bogota apartment listings for sale and rent, and keep their history.
- Publish **listing-level data** and aggregates through a free API, bulk files and a website.
- A broken scraper must never take the public site down or publish bad data.

Not goals: user accounts, other cities, real-time data, a job cluster.

## Shape

```
HOME MACHINE (private)                          SERVER (public, Caddy)

portals
  |  crawl
raw archive (.jsonl.gz)
  |  parse + validate
PostgreSQL + PostGIS (full data)
  |  build + quality checks
release (public columns only) --- upload --->  import --> PostgreSQL (public data) --> API /api/v1
                                           \-> static files --> website, bulk downloads
```

The only thing that crosses to the server is a release. Private data (raw pages
and publisher or agent details) never leaves home, so a compromised server or a
bug in the API cannot expose it.

## Repositories

Two repositories (see [ADR 0001](adr/0001-two-repositories.md)).

```
cuadra-api/
  pyproject.toml          one Python project, dependency groups: pipeline, api
  src/cuadra/
    core/                 record schemas, database models, config, logging
    pipeline/             spiders, parsers, cleaning, matching, geo, release build
    api/                  FastAPI app (from basic_api), release import
  migrations/             Alembic, one history
  openapi.json            generated, committed; the contract with cuadra-web
  tests/                  fixtures of saved portal responses
  deploy/                 Caddy snippet for /api, systemd units, deploy script
  docs/

cuadra-web/               React app (from Bastardpedia), with its own deploy
```

Rules:

- `api` and `pipeline` both import `core`. They never import each other.
- The server installs the `api` group only, so it never has Scrapy.
- `cuadra-api` CI fails if `openapi.json` is out of date. `cuadra-web` generates
  its types from that file.

## Pipeline

### Collection

- Scrapy with plain HTTP requests. Add a browser only for a site that needs one.
- Sources, in order: Fincaraiz, Metrocuadrado, Ciencuadras. Habi later.
- Weekly full crawl, one lock per source. Started by hand until the systemd
  timers are added at the end of v0.1.
- Every response is written to the raw archive before parsing, so a parser fix
  can reprocess old weeks.
- Before adding a source, read its terms of use and robots.txt and record the
  result in `docs/sources.md`.

### Validation

- A Pydantic model per source maps to one `ListingRecord` in `core`.
- A record that fails goes to a quarantine table with the reason.
- Ranges (price, area, price per m2) live in one config file.

### History

- Each crawl records what it saw. A price observation is stored per listing and crawl.
- A listing is **inactive** after it is missing from 2 successful full crawls in
  a row. Partial or failed crawls never mark anything inactive.
- "Days on market" means days between first and last seen **by this project**.
  It is a lower bound for listings that already existed at the first crawl.

### Property matching

One home is often listed several times and on several portals. Match on
operation type, location (within a small distance), area, rooms, bathrooms and
price. Keep the listings and group them under a `property`. Aggregates count
properties, not listings. Check the rule against a hand-labelled sample before
trusting it.

### Enrichment

Spatial joins in PostGIS: localidad, barrio, estrato of the block, distance to
TransMilenio, Metro line 1, parks and malls. Each layer records its source,
licence and download date.

## Database (home)

| Table | Key columns |
|---|---|
| `source` | id, name, terms_checked_at |
| `crawl_run` | id, source_id, started_at, finished_at, status, counts |
| `listing` | id (UUIDv7), source_id, external_id, property_id, first_seen, last_seen, active; unique (source_id, external_id) |
| `listing_detail` | listing_id, operation, type, area_m2, rooms, bathrooms, parking, stratum, age_band, admin_fee, amenities, exact point |
| `price_observation` | listing_id, crawl_run_id, operation, price_cop |
| `property` | id (UUIDv7), zone_id |
| `zone` | id, level, name, parent_id, geometry |
| `quarantine` | crawl_run_id, raw_ref, reason |
| `release` | id, built_at, methodology_version, stats |

Prices are integers in COP. Timestamps are UTC.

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
price_history.parquet
market_localidad.csv / .parquet
market_barrio.csv / .parquet
zones_barrios.geojson       boundaries with figures, for the price map
zones_localidades.geojson
metadata.json               counts, source mix, dropped rows, crawl dates, checksums
```

A release is **blocked** until a person overrides it when, against the previous one:

- listings from any source fall by more than 30%;
- a field's empty rate rises by more than 10 points;
- a city median moves by more than 15%;
- a source has no successful full crawl in the period.

These thresholds are starting values. Aggregates with fewer than 30 properties
are left blank.

### Price map

Color barrio polygons by median price per m2, with sale and rent as separate
layers. A point heat map would show where listings are concentrated, not where
prices are high. Barrios without enough data are grey. A finer hexagon grid can
come later. Credit IDECA for the boundaries.

## API

Built from `basic_api`.

**Keep:** config, logging, request ID, health check, body limit, tests, CI,
release script.
**Drop:** users, JWT, the client API key, the example route.
**Change:** Alembic instead of `create_all`; run uvicorn with `--proxy-headers`
and `--forwarded-allow-ips` set to Caddy's address, so rate limits see real clients.

Read-only, no key, rate limited per IP (start at 60 requests a minute).

| Endpoint | Returns |
|---|---|
| `GET /api/v1/listings` | listings, filtered by operation, zone, price, area, rooms, stratum, active |
| `GET /api/v1/listings/{id}` | one listing with its price history, address, portal URL and exact point |
| `GET /api/v1/zones` | zones as GeoJSON with their figures |
| `GET /api/v1/market` | aggregates by zone, operation, type, stratum |
| `GET /api/v1/market/series` | the same over time |
| `GET /api/v1/releases` | releases and file links |

- Keyset pagination with a capped page size.
- `ETag` and `Cache-Control`; data only changes on import.
- Every response names the release it came from.
- Point heavy users to the bulk files, which Caddy serves directly.

The server imports a release into new tables and swaps them in one transaction,
so readers never see half a release.

## Website

Reuse from Bastardpedia: design token build, data source adapter, filters in the
URL, precompressed build, Caddy config, deploy script.

| Route | Content |
|---|---|
| `/` | headline figures and trends |
| `/map` | price per m2 by barrio |
| `/barrios/:slug` | prices, rent, yield, history, listings |
| `/listings` | searchable table, served by the API |
| `/compare` | two to four zones side by side |
| `/downloads` | releases |
| `/methodology` | sources, rules, limits, licence, removal requests |

Aggregate pages read static JSON from the release, so they work if the API is
down. Only listing search needs the API. Use MapLibre with self-hosted tiles and
check that its worker setup fits the strict CSP. Serve the API under the same
host, so `connect-src 'self'` still holds.

## Operations

- Back up the home database and raw archive off that machine. History cannot be
  crawled again.
- Alert on a failed crawl, a blocked release and a failed health check.
- The two repositories deploy separately; publishing data needs no deploy.

## Licences

- Code and the data this project collects: MIT. It cannot grant rights that
  belong to the portals.
- Data: if it includes the original project's datasets, CC BY-NC-SA 4.0 with
  attribution to Builker. Copying original code carries the same terms.
- Map and layer sources: keep each attribution on `/methodology`.

## Build order

1. `core`, one spider (Fincaraiz), raw archive, database, validation. Start
   weekly crawls by hand: history only grows while they run.
2. Second source (Metrocuadrado), property matching, enrichment, first release.
3. API: import and listing endpoints.
4. Website: map, barrio pages, listings, downloads.
5. Import older data: the April 2025 snapshot and the original's 2023-2024
   releases. Their fields have not been compared with this schema.
6. Trends, rental yield, price models.

The systemd timers come last in v0.1.

Publish nothing until step 2's release has been reviewed by hand.

## Open decisions

- Publish the old snapshot's listings, or use them for aggregates only?
- Project name and host.
