-- The home database, first version (docs/DATA_MODEL.md).

CREATE EXTENSION IF NOT EXISTS postgis;

-- MAGNA-SIRGAS / Origen-Nacional, the metric projection for Colombia. PostGIS
-- images do not necessarily ship it, and geom_m columns need it.
INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, proj4text, srtext)
VALUES (9377, 'EPSG', 9377,
  '+proj=tmerc +lat_0=4 +lon_0=-73 +k=0.9992 +x_0=5000000 +y_0=2000000 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs',
  'PROJCS["MAGNA-SIRGAS / Origen-Nacional",GEOGCS["MAGNA-SIRGAS",DATUM["Marco_Geocentrico_Nacional_de_Referencia",SPHEROID["GRS 1980",6378137,298.257222101],TOWGS84[0,0,0,0,0,0,0]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",4],PARAMETER["central_meridian",-73],PARAMETER["scale_factor",0.9992],PARAMETER["false_easting",5000000],PARAMETER["false_northing",2000000],UNIT["metre",1],AUTHORITY["EPSG","9377"]]')
ON CONFLICT (srid) DO NOTHING;

CREATE SCHEMA core;     -- facts that may be published
CREATE SCHEMA private;  -- never leaves the home machine
CREATE SCHEMA publish;  -- views: exactly what a release contains

-- Reference data ------------------------------------------------------------

CREATE TABLE core.source (
    id    smallint PRIMARY KEY,
    code  text NOT NULL UNIQUE          -- fincaraiz, metrocuadrado, habi
);

CREATE TABLE core.property_type (
    id    smallint PRIMARY KEY,
    code  text NOT NULL UNIQUE          -- apartment, house
);

CREATE TABLE core.zone (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    level      text NOT NULL CHECK (level IN ('localidad', 'barrio', 'estrato_block')),  -- barrio: catastral sector
    code       text NOT NULL,           -- the layer's own identifier
    name       text,
    parent_id  integer REFERENCES core.zone,
    stratum    smallint CHECK (stratum BETWEEN 1 AND 6),  -- estrato_block only
    source     text NOT NULL,
    version    date NOT NULL,           -- download date of the layer
    geom       geometry(MultiPolygon, 4326) NOT NULL,
    UNIQUE (level, code, version)
);
CREATE INDEX zone_geom_gix ON core.zone USING gist (geom);

CREATE TABLE core.zone_indicator (       -- population, theft and the like
    zone_id    integer NOT NULL REFERENCES core.zone,
    indicator  text NOT NULL,
    period     date NOT NULL,
    value      numeric NOT NULL,
    PRIMARY KEY (zone_id, indicator, period)
);

CREATE TABLE core.poi_layer (
    id       smallint PRIMARY KEY,
    code     text NOT NULL UNIQUE,      -- transmilenio, park, mall, metro_l1
    source   text NOT NULL,
    licence  text,
    version  date NOT NULL
);

CREATE TABLE core.poi (
    id        integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    layer_id  smallint NOT NULL REFERENCES core.poi_layer,
    name      text,
    geom      geometry(Geometry, 4326) NOT NULL,
    -- metres, MAGNA-SIRGAS / Origen-Nacional
    geom_m    geometry(Geometry, 9377) GENERATED ALWAYS AS (ST_Transform(geom, 9377)) STORED
);
CREATE INDEX poi_geom_m_gix ON core.poi USING gist (geom_m);
CREATE INDEX poi_layer_ix ON core.poi (layer_id);

CREATE TABLE core.amenity (
    id        smallint PRIMARY KEY,
    code      text NOT NULL UNIQUE,     -- elevator, gym, pool
    category  text NOT NULL CHECK (category IN ('unit', 'building', 'surroundings'))
);

-- How each portal words an amenity. Adding a wording is an insert.
CREATE TABLE core.amenity_alias (
    source_id   smallint NOT NULL REFERENCES core.source,
    raw_name    text NOT NULL,
    amenity_id  smallint NOT NULL REFERENCES core.amenity,
    PRIMARY KEY (source_id, raw_name)
);

-- Registry for the long tail kept in listing.attributes. A key that is not
-- listed here with is_public = true is never published.
CREATE TABLE core.attribute_definition (
    key          text PRIMARY KEY CHECK (key ~ '^[a-z][a-z0-9_]*$'),
    value_type   text NOT NULL CHECK (value_type IN ('boolean', 'integer', 'number', 'text')),
    unit         text,
    is_public    boolean NOT NULL DEFAULT false,
    description  text NOT NULL
);

INSERT INTO core.source VALUES (1, 'fincaraiz'), (2, 'metrocuadrado'), (3, 'habi');
INSERT INTO core.property_type VALUES (1, 'apartment'), (2, 'house');

-- Collection ----------------------------------------------------------------

CREATE TABLE core.crawl_run (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id     smallint NOT NULL REFERENCES core.source,
    run_key       text NOT NULL,        -- the run's directory in the raw archive
    started_at    timestamptz NOT NULL,
    finished_at   timestamptz,
    status        text NOT NULL CHECK (status IN ('running', 'complete', 'partial', 'failed', 'imported')),
    code_version  text,
    stats         jsonb NOT NULL DEFAULT '{}',
    UNIQUE (source_id, run_key)
);

CREATE TABLE core.property (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    public_id   uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    matched_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.listing (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    public_id          uuid NOT NULL UNIQUE,  -- UUIDv5 of dataset, source, external_id
    dataset            text NOT NULL DEFAULT 'live' CHECK (dataset IN ('live', 'april_2025')),
    source_id          smallint NOT NULL REFERENCES core.source,
    external_id        text NOT NULL,
    url                text,
    project_code       text,            -- new-build project the listing belongs to
    property_id        bigint REFERENCES core.property,
    property_type_id   smallint NOT NULL REFERENCES core.property_type,

    area_m2            numeric(8,2) CHECK (area_m2 > 0),
    private_area_m2    numeric(8,2) CHECK (private_area_m2 > 0),
    bedrooms           smallint CHECK (bedrooms >= 0),
    bathrooms          smallint CHECK (bathrooms >= 0),
    parking_spaces     smallint CHECK (parking_spaces >= 0),
    floor              smallint,
    stratum_reported   smallint CHECK (stratum_reported BETWEEN 1 AND 6),
    admin_fee_cop      bigint CHECK (admin_fee_cop > 0),
    age_years          int4range,       -- portals use different bands
    build_status       text CHECK (build_status IN ('new', 'used', 'under_construction', 'off_plan')),
    is_remodelled      boolean,

    address            text,
    address_hidden     boolean NOT NULL DEFAULT false,  -- portal flag
    source_zone        text,            -- portal wording ("sector")
    source_barrio      text,
    geom               geometry(Point, 4326),
    geom_m             geometry(Point, 9377) GENERATED ALWAYS AS (ST_Transform(geom, 9377)) STORED,
    geo_precision      text NOT NULL DEFAULT 'unknown' CHECK (geo_precision IN ('portal', 'approximate', 'adjusted', 'unknown')),
    localidad_id       integer REFERENCES core.zone,
    barrio_id          integer REFERENCES core.zone,
    stratum_official   smallint CHECK (stratum_official BETWEEN 1 AND 6),

    attributes         jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(attributes) = 'object'),

    source_created_at  timestamptz,
    source_updated_at  timestamptz,
    first_seen_at      timestamptz NOT NULL,
    last_seen_at       timestamptz NOT NULL,

    UNIQUE (dataset, source_id, external_id),
    CHECK (last_seen_at >= first_seen_at)
) WITH (fillfactor = 90);
CREATE INDEX listing_geom_gix    ON core.listing USING gist (geom);
CREATE INDEX listing_barrio_ix   ON core.listing (barrio_id);
CREATE INDEX listing_property_ix ON core.listing (property_id) WHERE property_id IS NOT NULL;

-- One portal listing can be for sale, for rent, or both.
CREATE TABLE core.listing_offer (
    listing_id     bigint NOT NULL REFERENCES core.listing ON DELETE CASCADE,
    operation      text NOT NULL CHECK (operation IN ('sale', 'rent')),
    price_cop      bigint CHECK (price_cop > 0),       -- latest
    first_seen_at  timestamptz NOT NULL,
    last_seen_at   timestamptz NOT NULL,
    missed_crawls  smallint NOT NULL DEFAULT 0,      -- 2 for imported history
    is_active      boolean GENERATED ALWAYS AS (missed_crawls < 2) STORED,
    PRIMARY KEY (listing_id, operation)
) WITH (fillfactor = 90);

CREATE TABLE core.price_observation (
    listing_id    bigint NOT NULL,
    operation     text NOT NULL,
    crawl_run_id  integer NOT NULL REFERENCES core.crawl_run,
    price_cop     bigint CHECK (price_cop > 0),        -- null: seen, price hidden
    observed_at   timestamptz NOT NULL,
    PRIMARY KEY (listing_id, operation, crawl_run_id),
    FOREIGN KEY (listing_id, operation) REFERENCES core.listing_offer ON DELETE CASCADE
);
CREATE INDEX price_observation_run_ix ON core.price_observation (crawl_run_id);

-- Changes to anything but price, for later analysis.
CREATE TABLE core.listing_change (
    listing_id    bigint NOT NULL REFERENCES core.listing ON DELETE CASCADE,
    crawl_run_id  integer NOT NULL REFERENCES core.crawl_run,
    changes       jsonb NOT NULL,       -- {"area_m2": [60, 62]}
    PRIMARY KEY (listing_id, crawl_run_id)
);

CREATE TABLE core.listing_amenity (
    listing_id  bigint NOT NULL REFERENCES core.listing ON DELETE CASCADE,
    amenity_id  smallint NOT NULL REFERENCES core.amenity,
    PRIMARY KEY (listing_id, amenity_id)
);

CREATE TABLE core.listing_poi (          -- nearest place of each layer
    listing_id  bigint NOT NULL REFERENCES core.listing ON DELETE CASCADE,
    layer_id    smallint NOT NULL REFERENCES core.poi_layer,
    poi_id      integer NOT NULL REFERENCES core.poi ON DELETE CASCADE,
    distance_m  integer NOT NULL CHECK (distance_m >= 0),
    PRIMARY KEY (listing_id, layer_id)
);

-- Quality rules a listing breaks (config/outliers.toml). Recomputed, not history.
CREATE TABLE core.listing_flag (
    listing_id     bigint NOT NULL REFERENCES core.listing ON DELETE CASCADE,
    operation      text CHECK (operation IN ('sale', 'rent')),  -- null: whole listing
    rule           text NOT NULL,
    score          numeric,
    rules_version  text NOT NULL,
    flagged_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (listing_id, operation, rule)
);

CREATE TABLE core.suppression (          -- removal requests
    source_id     smallint NOT NULL REFERENCES core.source,
    external_id   text NOT NULL,
    requested_on  date NOT NULL,
    note          text,
    PRIMARY KEY (source_id, external_id)
);

-- Private -------------------------------------------------------------------

CREATE TABLE private.listing_detail (
    listing_id      bigint PRIMARY KEY REFERENCES core.listing ON DELETE CASCADE,
    title           text,
    description     text,
    publisher_name  text,
    extra           jsonb NOT NULL DEFAULT '{}'  -- unregistered source fields
);

CREATE TABLE private.listing_image (
    listing_id  bigint NOT NULL REFERENCES core.listing ON DELETE CASCADE,
    position    smallint NOT NULL,
    url         text NOT NULL,
    PRIMARY KEY (listing_id, position)
);

CREATE TABLE private.quarantine (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    crawl_run_id  integer NOT NULL REFERENCES core.crawl_run,
    external_id   text,
    reason        text NOT NULL,
    raw_ref       text NOT NULL           -- file and line in the raw archive
);

-- What a release contains ---------------------------------------------------
-- The column list of these views is the publication allow-list.

CREATE VIEW publish.listing AS
SELECT l.public_id AS listing_id,
       p.public_id AS property_id,
       l.dataset,
       s.code AS source,
       l.external_id,
       l.url,
       l.project_code,
       t.code AS property_type,
       sale.price_cop AS sale_price_cop,
       rent.price_cop AS rent_price_cop,
       l.admin_fee_cop,
       l.area_m2,
       l.private_area_m2,
       l.bedrooms,
       l.bathrooms,
       l.parking_spaces,
       l.floor,
       COALESCE(l.stratum_official, l.stratum_reported) AS stratum,
       lower(l.age_years) AS age_min_years,
       upper(l.age_years) - 1 AS age_max_years,
       l.build_status,
       l.is_remodelled,
       CASE WHEN l.address_hidden THEN NULL ELSE l.address END AS address,
       ST_Y(l.geom) AS latitude,
       ST_X(l.geom) AS longitude,
       l.geo_precision,
       l.source_zone AS portal_zone,
       loc.code AS localidad_code,
       loc.name AS localidad,
       bar.code AS barrio_code,
       bar.name AS barrio,
       COALESCE((SELECT array_agg(a.code ORDER BY a.code)
                   FROM core.listing_amenity la JOIN core.amenity a ON a.id = la.amenity_id
                  WHERE la.listing_id = l.id), '{}') AS amenities,
       COALESCE((SELECT jsonb_object_agg(pl.code, jsonb_build_object('name', poi.name, 'distance_m', lp.distance_m))
                   FROM core.listing_poi lp
                   JOIN core.poi_layer pl ON pl.id = lp.layer_id
                   JOIN core.poi poi ON poi.id = lp.poi_id
                  WHERE lp.listing_id = l.id), '{}') AS nearby,
       COALESCE((SELECT jsonb_object_agg(e.key, e.value)
                   FROM jsonb_each(l.attributes) e
                   JOIN core.attribute_definition d ON d.key = e.key AND d.is_public), '{}') AS attributes,
       l.first_seen_at,
       l.last_seen_at,
       COALESCE(sale.is_active, false) OR COALESCE(rent.is_active, false) AS is_active,
       -- 'rule' for the whole listing, 'sale:rule' or 'rent:rule' for one offer
       COALESCE((SELECT array_agg(concat_ws(':', f.operation, f.rule) ORDER BY f.operation, f.rule)
                   FROM core.listing_flag f WHERE f.listing_id = l.id), '{}') AS quality_flags
  FROM core.listing l
  JOIN core.source s ON s.id = l.source_id
  JOIN core.property_type t ON t.id = l.property_type_id
  LEFT JOIN core.property p ON p.id = l.property_id
  LEFT JOIN core.listing_offer sale ON sale.listing_id = l.id AND sale.operation = 'sale'
  LEFT JOIN core.listing_offer rent ON rent.listing_id = l.id AND rent.operation = 'rent'
  LEFT JOIN core.zone loc ON loc.id = l.localidad_id
  LEFT JOIN core.zone bar ON bar.id = l.barrio_id
 WHERE NOT EXISTS (SELECT 1 FROM core.suppression x
                    WHERE x.source_id = l.source_id AND x.external_id = l.external_id);

-- Changes only: the first observation of an offer, then each new price. A null
-- price means the portal stopped showing it.
CREATE VIEW publish.price_history AS
SELECT l.public_id AS listing_id, o.operation, o.observed_at, o.price_cop
  FROM (SELECT listing_id, operation, observed_at, price_cop,
               row_number() OVER w AS n,
               lag(price_cop) OVER w AS previous_price_cop
          FROM core.price_observation
        WINDOW w AS (PARTITION BY listing_id, operation ORDER BY observed_at)) o
  JOIN core.listing l ON l.id = o.listing_id
 WHERE (o.n = 1 OR o.price_cop IS DISTINCT FROM o.previous_price_cop)
   AND NOT EXISTS (SELECT 1 FROM core.suppression x
                    WHERE x.source_id = l.source_id AND x.external_id = l.external_id);
