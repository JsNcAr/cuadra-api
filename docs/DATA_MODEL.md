# Data model

Status: built, 2026-12-30.

The home database is defined by the Alembic migrations in
[migrations/](../migrations/versions/0001_initial.sql), which are the source of
truth. The server database is created at each import from
[schema.sql](../src/cuadra/api/schema.sql). This page explains both.

## Two databases

| | Home | Server |
|---|---|---|
| Holds | everything, over all time | one release |
| Shape | normalised | one flat row per listing |
| Written by | pipeline | release importer only |
| Personal data | in schema `private` | none (NFR-05) |

The home database has three schemas: `core` (publishable facts), `private`
(never leaves the machine) and `publish` (views that define a release).

## Home database

### Listings and prices

```mermaid
erDiagram
    source ||--o{ crawl_run : has
    source ||--o{ listing : provides
    property_type ||--o{ listing : types
    property |o--o{ listing : groups
    listing ||--|{ listing_offer : "offered as"
    listing_offer ||--o{ price_observation : priced
    crawl_run ||--o{ price_observation : records
    listing ||--o{ listing_change : changes
    listing ||--o{ listing_flag : flagged
    listing ||--o| listing_detail : "private text"
    listing ||--o{ listing_image : "private images"
    crawl_run ||--o{ quarantine : rejects

    listing {
        bigint id PK
        uuid public_id UK
        text dataset "live or april_2025"
        smallint source_id FK
        text external_id
        text url
        numeric area_m2
        smallint bedrooms
        smallint bathrooms
        smallint parking_spaces
        bigint admin_fee_cop
        int4range age_years
        point geom "SRID 4326"
        point geom_m "SRID 9377, generated"
        integer localidad_id FK
        integer barrio_id FK
        jsonb attributes
        timestamptz first_seen_at
        timestamptz last_seen_at
    }
    listing_offer {
        bigint listing_id PK
        text operation PK "sale or rent"
        bigint price_cop "latest"
        smallint missed_crawls
        boolean is_active "generated"
    }
    price_observation {
        bigint listing_id PK
        text operation PK
        integer crawl_run_id PK
        bigint price_cop
        timestamptz observed_at
    }
```

The diagram shows the main columns only.

### Geography, places and amenities

```mermaid
erDiagram
    zone |o--o{ zone : contains
    zone ||--o{ zone_indicator : measured
    zone ||--o{ listing : locates
    poi_layer ||--o{ poi : contains
    listing ||--o{ listing_poi : "nearest per layer"
    poi ||--o{ listing_poi : nearest
    listing ||--o{ listing_amenity : has
    amenity ||--o{ listing_amenity : flags
    amenity ||--o{ amenity_alias : "worded as"
    source ||--o{ amenity_alias : uses

    zone {
        integer id PK
        text level "localidad, barrio, estrato_block"
        text code
        text name
        date version
        multipolygon geom
    }
    poi {
        integer id PK
        smallint layer_id FK
        text name
        geometry geom
        geometry geom_m "generated"
    }
    listing_poi {
        bigint listing_id PK
        smallint layer_id PK
        integer poi_id FK
        integer distance_m
    }
```

Two tables stand apart: `suppression` (removal requests, keyed by source and
external ID so they survive a re-import) and `attribute_definition`.

## Server database

```mermaid
erDiagram
    listing ||--o{ price_history : has
    zone ||--o{ zone_stat : summarised

    release {
        text name PK
        timestamptz built_at
        jsonb files
    }
    listing {
        uuid listing_id PK
        bigint sale_price_cop
        bigint rent_price_cop
        text barrio_code
        textarray amenities
        jsonb nearby
        jsonb attributes
        point geom
    }
    zone {
        text level PK
        text code PK
        multipolygon geom
    }
    zone_stat {
        text release PK
        text level PK
        text code PK
        text operation PK
        smallint stratum PK
        integer sample_size
        bigint median_price_m2_cop
        text status
    }
```

## Design decisions

| Decision | Reason |
|---|---|
| A listing has one `listing_offer` per operation | The old data had `VENTA Y ARRIENDO`; two price columns do not extend |
| `public_id` is a UUIDv5 of dataset, source and external ID | Rebuilding the database from raw files gives the same public IDs |
| `bigint` keys inside | Smaller and faster to join than UUIDs |
| Text with `CHECK` instead of enum types | Easier to change in a migration |
| Money is `bigint` COP, never float | Exact; observed values exceed 32 bits |
| Barrio means catastral sector | The old barrio source is gone; this layer is official and maintained |
| Doubtful values are flagged, not deleted | See [DATA_QUALITY.md](DATA_QUALITY.md) |
| Unknown is `NULL`, never 0 | Portals send 0 for "not given". Parking and bedrooms keep a real 0 |
| An amenity row means "reported". No row means unknown, not "no" | Portals only list what a publisher ticked |
| Age is a range | Portals use different bands |
| Portal wording and our result are both kept (`source_barrio` and `barrio_id`, `stratum_reported` and `stratum_official`) | Either can be checked or redone. The published `stratum` is the portal's, and the official block's only when the portal gives none |
| Zones and place layers carry a version | The April data used a newer station layer than the one in the old fork |
| `is_near` flags are not stored | They follow from `distance_m` and a threshold |

## Old fields

Every field of the April 2025 file has a place.

| Old field | New place | Public |
|---|---|---|
| `codigo` | `listing.external_id` | yes |
| `website` | `source` | yes |
| `url` | `listing.url` | yes |
| `tipo_propiedad` | `property_type` | yes |
| `tipo_operacion` | `listing_offer.operation` | yes |
| `precio_venta`, `precio_arriendo` | `listing_offer.price_cop` | yes |
| `timeline` | `price_observation` | yes |
| `datetime`, `last_view` | `first_seen_at`, `last_seen_at` | yes |
| `area` | `area_m2` | yes |
| `habitaciones`, `banos`, `parqueaderos` | `bedrooms`, `bathrooms`, `parking_spaces` | yes |
| `piso` | `floor` | yes |
| `closets` | attribute `closets` | yes, once registered |
| `administracion` | `admin_fee_cop` | yes |
| `estrato` | `stratum_reported` | yes |
| `antiguedad` | `age_years`, `build_status`, `is_remodelled` | yes |
| `estado` | `build_status` | yes |
| `direccion` | `address` | yes, unless the portal hides it |
| `latitud`, `longitud` | `geom` | yes |
| `coords_modified` | `geo_precision = 'adjusted'` | yes |
| `sector` | `source_zone` (published as `portal_zone`) | yes |
| `localidad`, `barrio` | `localidad_id`, `barrio_id` | yes |
| 10 amenity flags | `listing_amenity` | yes |
| `estacion_tm_cercana`, `distancia_estacion_tm_m` | `listing_poi`, layer `transmilenio` | yes |
| `parque_cercano`, `distancia_parque_m` | `listing_poi`, layer `park` | yes |
| `centro_comercial_cercano`, `distancia_centro_comercial_m` | `listing_poi`, layer `mall` | yes |
| `is_cerca_*` | derived from the distance | derived |
| `descripcion` | `private.listing_detail.description` | **no** (FR-22) |
| `compañia` | `private.listing_detail.publisher_name` | **no** (FR-22) |
| `imagenes` | `private.listing_image` | **no** (FR-22) |

The April import sets `dataset = 'april_2025'` and `missed_crawls = 2`, so these
listings never count as active.

## Adding fields later

| You want to add | Do this | Migration |
|---|---|---|
| An amenity | insert into `amenity` and `amenity_alias` | no |
| A portal's new wording | insert into `amenity_alias` | no |
| A minor listing field (balcony type, number of lifts) | register it in `attribute_definition`, fill `attributes`, re-parse the raw files | no |
| A kind of place (metro line 1, hospitals, schools) | insert into `poi_layer` and `poi`, compute `listing_poi` | no |
| A zone figure (theft, population) | insert into `zone_indicator` | no |
| A portal | insert into `source`, write a spider and parser | no |
| A field that is filtered or aggregated often | promote it from `attributes` to a column, in both databases and the view | yes |

Because every response is stored (FR-04), a new field can be filled for past
weeks too.

Nothing becomes public by accident: a new column is private until added to
`publish.listing`, and an attribute is private until registered with
`is_public = true`. This meets FR-21. Keep `matricula` (property registry
number) and apartment numbers private.

## PostGIS

- **Storage** is SRID 4326, which GeoJSON and web maps use.
- **Distances** use `geom_m` in SRID 9377 (MAGNA-SIRGAS / Origen-Nacional), in
  metres. It is a generated column, so it cannot drift from `geom`. The schema
  script registers 9377 because the PostGIS image lacks it.
- **Zone assignment** uses `ST_Intersects` and takes the smallest polygon when
  several overlap, as barrio layers do.
- **Nearest place** uses a GiST index and the `<->` operator.
- **Price map** is a choropleth: `zone` polygons joined to `zone_stat`.
  Simplify the polygons when building the release (FR-28).
- **Outside Bogota** or bad coordinates: no zone. The pipeline should quarantine
  points outside the city's bounding box.

## Performance

- Filtered listing pages use keyset pagination on `listing_id`.
- Aggregates are computed once per release, not per request.
- The importer loads a new schema and renames it, so readers never see half a
  release.
- `listing` and `listing_offer` use `fillfactor = 90`, leaving room for the
  weekly updates of `last_seen_at`.
- No partitioning. A weekly observation for every offer is roughly 4 million
  rows, about 0.5 GB, a year (estimate from the measured row size).
- No index on amenities or attributes: no requirement filters on them yet. Add
  a GIN index when one does.

## What was tested

On 2026-12-27, in `postgis/postgis:16-3.7`, with a throwaway loader.

| Check | Result |
|---|---|
| April listings loaded | 19,067 of 19,067 |
| Barrio from the spatial join equals the old value | 18,896 of 18,961 (99.7%) |
| TransMilenio distance, median difference from the old value | 5.8 m; larger differences come from the older station layer |
| Full `publish.listing` view | under 1 s |
| Server: one barrio page, 114,402 rows | 0.1 ms |
| Server: price, rooms, stratum and area filter | 3 ms |
| Server: map bounding box | 2 ms |
| Server: filter matching nothing (full scan) | 8 ms |
| Hidden address, private attribute, suppression | kept out of the view |

These are database times on this machine, not API response times (NFR-02).

Not tested: localidad and estrato-block assignment, parks and malls, import of
`timeline` history, the importer's schema swap, matching into `property`.

## Price history

The home database keeps one observation per offer and crawl (FR-12). A release,
and so the API, carries only changes: the first observation, then each new
price. First and last seen dates are on the listing.

## Validation rules for the pipeline

The database rejects impossible values, not unlikely ones. The April data
contains a sale price of 3.24 trillion pesos, an admin fee of 6,666 million and
an area of 9,090 m². Records outside the limits in
[config/quarantine.toml](../config/quarantine.toml) are quarantined, except
that an impossible admin fee or private area is blanked and the listing kept. On the
April data those limits catch 22 areas, 35 admin fees, 23 sale prices and 38
rents.

## Related

Layer sources are in [MAP_LAYERS.md](MAP_LAYERS.md). Outlier rules are in
[DATA_QUALITY.md](DATA_QUALITY.md).
