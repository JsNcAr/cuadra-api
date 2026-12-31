# Roadmap: pipeline and API

Status, 2026-12-30:

| Milestone | State |
|---|---|
| M0 Skeleton, M1 Collect, M2 Store, M3 Enrich, M4 Release, M5 API | Built and tested |
| Website support | Built |
| First deployment | Done |
| Backups | Pending |
| M6 Unattended | Not started; crawls are run by hand |

## Ordering rule

History starts at the first crawl and cannot be recovered. So collection comes
before everything that can be redone later: stored responses can be parsed,
enriched and published at any time (FR-04).

There are no dates. Each milestone ends when its exit check passes.

```mermaid
flowchart LR
    M0[M0 Skeleton] --> M1[M1 Collect]
    M1 --> M2[M2 Store] --> M3[M3 Enrich] --> M4[M4 Release] --> M5[M5 API] --> M6[M6 Unattended]
    M1 -.weekly crawls by hand.-> M6
```

## v0.1

### M0. Skeleton

- One Python project with dependency groups `pipeline` and `api`, from
  `basic_api`'s layout and tooling.
- `core`, `pipeline` and `api` packages; a check that `api` and `pipeline` never
  import each other.
- CI for lint, types and tests, required before merging (NFR-09).

**Exit:** the test suite passes in CI and its checks are required on `main`.
Until the first releases, the maintainer can still push directly.

### M1. Collect

- Fincaraiz spider (FR-01), then Metrocuadrado with the split by rooms and
  bathrooms (FR-02), each independent (FR-06).
- Raw archive written before any parsing (FR-04).
- A record of every run, kept as a file until the database exists (FR-05).
- At most 1 request a second per source (NFR-08).
- A weekly copy of the archive to another machine.

**Exit:** both sources crawled in full, sale and rent, with the number of unique
listings within 2% of the portal's own total (proposed). Weekly crawls by hand
start here and do not stop.

Test fixtures go in a public repository: remove names and phone numbers from
saved responses first.

### M2. Store

- First Alembic migration ([migrations/](../migrations/versions/0001_initial.sql)).
- One record schema, a parser per source, quarantine with the limits in
  `config/quarantine.toml` (FR-10, FR-11).
- Price observations (FR-12) and inactive marking (FR-13).
- Load every week collected so far, and move the run records in.
- Database backup added to the weekly copy, and one restore tried (NFR-06).

**Exit:** the database can be dropped and rebuilt from the raw archive with the
same listings and public IDs.

### M3. Enrich

- Import the layers in [MAP_LAYERS.md](MAP_LAYERS.md): localidad, barrio,
  estrato block, TransMilenio, parks, malls.
- Zone assignment (FR-15), station distance (FR-16), park and mall distance
  (FR-18).
- Quality flags from `config/outliers.toml` (FR-17).
- Property matching (FR-14), last, since it can slip.

**Exit:** known coordinates give known zones and distances; about 100 flagged and
100 unflagged listings labelled by hand, and the thresholds adjusted.

### M4. Release

- Release build: listings, price changes, aggregates, zones, metadata (FR-20),
  through the allow-list views (FR-21, FR-22, FR-23).
- Price map GeoJSON (FR-28) and the small-sample rule (FR-26).
- Quality gate (FR-24) and suppression (FR-25).

**Exit:** one release built and reviewed by hand. Nothing is published before
this. `cuadra-web` can start from these files.

### M5. API

- Import with a schema swap, no downtime (NFR-04, NFR-05).
- Listings, one listing, zones, market, series and releases (FR-30 to FR-38).
- Rate limit behind Caddy (NFR-03) and a load test (NFR-02).
- `openapi.json` committed and checked in CI.
- Deployed, with a contact address and a written removal procedure (NFR-10).

**Exit:** the reviewed release is served from the server and every endpoint has a
contract test.

### M6. Unattended

- Systemd timers for the weekly crawls (FR-03).
- Failure notices (NFR-07).
- Monthly release routine (NFR-01).

**Exit:** v0.1 is done as defined in [SCOPE.md](SCOPE.md): four consecutive
weekly crawls of both sources without manual fixes, a reviewed release imported,
and every `Must` requirement passing.

### Website support

FR-51 to FR-53, the files the website reads (map file, advert links and the
current release), and FR-47, finding a listing by its portal link. They can be built beside M6 and must be done before
the website's map.

**Exit:** a release holds both map files within their size limit, tested.

### What can slip

FR-06, FR-14, FR-16, FR-17, FR-18, FR-26, FR-35, FR-36 and NFR-01, NFR-02, NFR-07 are
`Should`. If one slips, it moves to v0.2.

## After v0.1

| Version | Contents |
|---|---|
| v0.2 | April 2025 listings as a historical category (FR-27), listing points as GeoJSON (FR-29), anything that slipped |
| v0.3 | A longer mall list and Metro line 1; rental yield; trends |
| Later | Ciencuadras and Habi; the 2023-2024 datasets; a price model |

## Risks to retire early

| Risk | Retired in |
|---|---|
| Its API key changes or is refused | watched from M1; Fincaraiz works without it |
| Outlier thresholds are untested against real adverts | M3 |
