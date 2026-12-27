"""Download the map layers and import them (config/layers.toml)."""

import csv
import io
import json
import logging
import shutil
import tomllib
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import psycopg

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Layer:
    code: str
    kind: str  # zone | poi
    url: str
    format: str
    crs: str
    licence: str
    code_field: str | None = None
    name_field: str | None = None
    stratum_field: str | None = None
    longitude_field: str | None = None
    latitude_field: str | None = None
    keep: dict[str, Any] = field(default_factory=dict)

    @property
    def filename(self) -> str:
        suffix = {"esri": "json", "geojson_zip": "zip"}.get(self.format, self.format)
        return f"{self.code}.{suffix}"


@dataclass(frozen=True)
class Feature:
    """One place. The geometry is GeoJSON, or lines of rings for Esri polygons."""

    properties: dict[str, Any]
    geojson: str | None = None
    rings: str | None = None


def load_layers(path: Path) -> list[Layer]:
    with path.open("rb") as file:
        return [Layer(**entry) for entry in tomllib.load(file)["layer"]]


def fetch(layers: list[Layer], data_dir: Path) -> None:
    """Download every layer into a directory named after today."""
    today = datetime.now(UTC).date().isoformat()
    for layer in layers:
        if not layer.url.startswith("https://"):
            raise ValueError(f"{layer.code}: only https is downloaded")
        directory = data_dir / "layers" / layer.code / today
        directory.mkdir(parents=True, exist_ok=True)
        partial = directory / f"{layer.filename}.part"
        request = urllib.request.Request(
            layer.url, headers={"User-Agent": "cuadra/0.1"}
        )
        with urllib.request.urlopen(request, timeout=600) as response:  # nosec B310
            with partial.open("wb") as file:
                shutil.copyfileobj(response, file)
        partial.replace(directory / layer.filename)
        logger.info("fetched %s", layer.code)


def newest(layer: Layer, data_dir: Path) -> tuple[Path, date]:
    """The latest download of a layer and its date."""
    files = sorted((data_dir / "layers" / layer.code).glob(f"*/{layer.filename}"))
    if not files:
        raise FileNotFoundError(f"{layer.code}: not downloaded; run `layers fetch`")
    return files[-1], date.fromisoformat(files[-1].parent.name)


def _ring_lines(rings: list[list[list[float]]]) -> str:
    lines = ",".join(
        "(" + ",".join(f"{float(p[0])} {float(p[1])}" for p in ring) + ")"
        for ring in rings
    )
    return f"MULTILINESTRING({lines})"


def read(layer: Layer, content: bytes) -> list[Feature]:
    """The features of a downloaded layer file."""
    features: list[Feature] = []
    if layer.format == "csv":
        for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
            point = [
                float(row[str(layer.longitude_field)]),
                float(row[str(layer.latitude_field)]),
            ]
            geometry = json.dumps({"type": "Point", "coordinates": point})
            features.append(Feature(row, geojson=geometry))
    else:
        if layer.format == "geojson_zip":
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                content = archive.read(archive.namelist()[0])
        document = json.loads(content.decode("utf-8-sig"))
        for entry in document["features"]:
            if entry.get("geometry") is None:
                continue
            if layer.format == "esri":
                rings = _ring_lines(entry["geometry"]["rings"])
                features.append(Feature(entry["attributes"], rings=rings))
            else:
                geometry = json.dumps(entry["geometry"])
                features.append(Feature(entry["properties"], geojson=geometry))
    return [
        feature
        for feature in features
        if all(feature.properties.get(k) == v for k, v in layer.keep.items())
    ]


def _text(feature: Feature, name: str | None) -> str | None:
    value = feature.properties.get(name) if name else None
    return str(value).strip() or None if value is not None else None


def _stage(cursor: psycopg.Cursor[Any], layer: Layer, features: list[Feature]) -> None:
    """Put a layer's features in s_feature, as valid geometry in EPSG:4326."""
    cursor.execute(
        """CREATE TEMP TABLE s_feature (code text, name text, stratum smallint,
               geojson text, rings text) ON COMMIT DROP"""
    )
    with cursor.copy("COPY s_feature FROM STDIN") as copy:
        for feature in features:
            stratum = None
            if layer.stratum_field:
                value = feature.properties.get(layer.stratum_field)
                stratum = value if value in range(1, 7) else None
            copy.write_row(
                (
                    _text(feature, layer.code_field),
                    _text(feature, layer.name_field),
                    stratum,
                    feature.geojson,
                    feature.rings,
                )
            )
    source = (
        f"ST_Transform(ST_SetSRID(g, {int(layer.crs)}), 4326)"
        if layer.crs.isdigit()
        else "ST_Transform(g, %(proj)s, 4326)"
    )
    cursor.execute(
        f"""
        CREATE TEMP TABLE s_shape ON COMMIT DROP AS
        SELECT code, name, stratum, ST_MakeValid({source}) AS geom FROM (
            SELECT code, name, stratum,
                   CASE WHEN rings IS NULL
                        THEN ST_SetSRID(ST_GeomFromGeoJSON(geojson), 0)
                        ELSE ST_BuildArea(ST_GeomFromText(rings))
                   END AS g
              FROM s_feature) x
         WHERE g IS NOT NULL
        """,
        {"proj": layer.crs},
    )


def import_layer(
    connection: psycopg.Connection[Any],
    layer: Layer,
    features: list[Feature],
    version: date,
) -> int:
    """Replace a layer with these features. Listings are assigned by `enrich`."""
    if not features:
        raise ValueError(f"{layer.code}: the file has no features")
    with connection.transaction(), connection.cursor() as cursor:
        _stage(cursor, layer, features)
        if layer.kind == "zone":
            _replace_zones(cursor, layer, version)
        else:
            _replace_places(cursor, layer, version)
        count = cursor.rowcount
        cursor.execute("DROP TABLE s_feature, s_shape")
    return count


def _replace_zones(cursor: psycopg.Cursor[Any], layer: Layer, version: date) -> None:
    values = {"level": layer.code, "source": layer.url, "version": version}
    column = {"localidad": "localidad_id", "barrio": "barrio_id"}.get(layer.code)
    if column:
        cursor.execute(f"UPDATE core.listing SET {column} = NULL")
    cursor.execute(
        """UPDATE core.zone SET parent_id = NULL WHERE parent_id IN
               (SELECT id FROM core.zone WHERE level = %(level)s)""",
        values,
    )
    cursor.execute("DELETE FROM core.zone WHERE level = %(level)s", values)
    # A code can cover several shapes, so they are joined.
    cursor.execute(
        """
        INSERT INTO core.zone (level, code, name, stratum, source, version, geom)
        SELECT %(level)s, code, min(name), max(stratum), %(source)s, %(version)s,
               ST_Multi(ST_CollectionExtract(ST_Union(geom), 3))
          FROM s_shape WHERE code IS NOT NULL GROUP BY code ORDER BY code
        """,
        values,
    )


def _replace_places(cursor: psycopg.Cursor[Any], layer: Layer, version: date) -> None:
    cursor.execute(
        """
        INSERT INTO core.poi_layer (id, code, source, licence, version)
        SELECT COALESCE(max(id), 0) + 1, %(code)s, %(source)s, %(licence)s, %(version)s
          FROM core.poi_layer
        ON CONFLICT (code) DO UPDATE SET source = excluded.source,
               licence = excluded.licence, version = excluded.version
        """,
        {
            "code": layer.code,
            "source": layer.url,
            "licence": layer.licence,
            "version": version,
        },
    )
    cursor.execute(
        "DELETE FROM core.poi WHERE layer_id ="
        " (SELECT id FROM core.poi_layer WHERE code = %s)",
        (layer.code,),
    )
    cursor.execute(
        """
        INSERT INTO core.poi (layer_id, name, geom)
        SELECT l.id, s.name, s.geom FROM s_shape s, core.poi_layer l WHERE l.code = %s
        """,
        (layer.code,),
    )


def import_all(url: str, layers: list[Layer], data_dir: Path) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        for layer in layers:
            path, version = newest(layer, data_dir)
            features = read(layer, path.read_bytes())
            count = import_layer(connection, layer, features, version)
            logger.info("imported %s: %d, version %s", layer.code, count, version)
