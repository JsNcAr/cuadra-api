-- The server database: a read-only copy of one release. The importer creates
-- these tables in a new schema, fills them, and swaps it for `api` (NFR-04).
-- {schema} is replaced by that name.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA {schema};

CREATE TABLE {schema}.release (
    name                 text PRIMARY KEY,      -- bogota-2027-01
    built_at             timestamptz NOT NULL,
    licence              text NOT NULL,
    flag_rules_version   text,
    is_current           boolean NOT NULL,      -- the one the other tables hold
    files                jsonb NOT NULL         -- name, size, sha256
);

-- One flat row per listing: the columns of publish.listing.
CREATE TABLE {schema}.listing (
    listing_id      uuid PRIMARY KEY,
    property_id     uuid,
    dataset         text NOT NULL,
    source          text NOT NULL,
    external_id     text NOT NULL,
    url             text,
    project_code    text,
    property_type   text NOT NULL,
    sale_price_cop  bigint,
    rent_price_cop  bigint,
    admin_fee_cop   bigint,
    area_m2         numeric(8,2),
    private_area_m2 numeric(8,2),
    bedrooms        smallint,
    bathrooms       smallint,
    parking_spaces  smallint,
    floor           smallint,
    stratum         smallint,
    age_min_years   integer,
    age_max_years   integer,
    build_status    text,
    is_remodelled   boolean,
    address         text,
    latitude        double precision,
    longitude       double precision,
    geo_precision   text NOT NULL,
    portal_zone     text,
    localidad_code  text,
    localidad       text,
    barrio_code     text,
    barrio          text,
    amenities       text[] NOT NULL,
    nearby          jsonb NOT NULL,
    attributes      jsonb NOT NULL,
    first_seen_at   timestamptz NOT NULL,
    last_seen_at    timestamptz NOT NULL,
    is_active       boolean NOT NULL,
    quality_flags   text[] NOT NULL,
    data_conflicts  text[] NOT NULL DEFAULT '{}',
    geom            geometry(Point, 4326)
        GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)) STORED
);
-- listing_id is the cursor, so it closes each filter index.
CREATE INDEX listing_barrio_ix    ON {schema}.listing (barrio_code, listing_id);
CREATE INDEX listing_localidad_ix ON {schema}.listing (localidad_code, listing_id);
CREATE INDEX listing_sale_ix      ON {schema}.listing (sale_price_cop) WHERE sale_price_cop IS NOT NULL;
CREATE INDEX listing_rent_ix      ON {schema}.listing (rent_price_cop) WHERE rent_price_cop IS NOT NULL;
CREATE INDEX listing_external_ix  ON {schema}.listing (external_id);
CREATE INDEX listing_geom_gix     ON {schema}.listing USING gist (geom);

CREATE TABLE {schema}.price_history (
    listing_id   uuid NOT NULL REFERENCES {schema}.listing,
    operation    text NOT NULL,
    observed_at  timestamptz NOT NULL,
    price_cop    bigint,
    PRIMARY KEY (listing_id, operation, observed_at)
);

CREATE TABLE {schema}.zone (
    level       text NOT NULL,
    code        text NOT NULL,
    name        text,
    geom        geometry(Geometry, 4326) NOT NULL,      -- simplified for the web
    PRIMARY KEY (level, code)
);

-- Aggregates are computed when the release is built, never per request. A
-- release carries the whole series (FR-35).
CREATE TABLE {schema}.zone_stat (
    release              text NOT NULL,
    level                text NOT NULL,         -- city, localidad, barrio
    code                 text NOT NULL,
    operation            text NOT NULL,
    stratum              smallint NOT NULL,     -- 0: all strata
    sample_size          integer NOT NULL,
    median_price_cop     bigint,
    median_price_m2_cop  bigint,
    p25_price_m2_cop     bigint,
    p75_price_m2_cop     bigint,
    status               text NOT NULL CHECK (status IN ('ok', 'small_sample')),
    PRIMARY KEY (release, level, code, operation, stratum)
);
