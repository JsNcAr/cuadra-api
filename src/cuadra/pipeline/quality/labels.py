"""
Samples to check by hand, and the precision they give.

`sample` writes CSV files with an empty `verdict` column: y when the flag or the
match is right, n when it is wrong. `score` reads them back.
"""

import csv
from pathlib import Path
from typing import Any, LiteralString

import psycopg

LISTING = """
    l.url, l.area_m2, l.bedrooms, l.bathrooms,
    COALESCE(l.stratum_official, l.stratum_reported) AS stratum, z.name AS barrio,
    l.admin_fee_cop,
    (SELECT price_cop FROM core.listing_offer o
      WHERE o.listing_id = l.id AND o.operation = 'sale') AS sale_cop,
    (SELECT price_cop FROM core.listing_offer o
      WHERE o.listing_id = l.id AND o.operation = 'rent') AS rent_cop
  FROM core.listing l LEFT JOIN core.zone z ON z.id = l.barrio_id
"""
# md5 gives a mixed order that is the same on every export.
SAMPLES: dict[str, LiteralString] = {
    "flagged": f"""
        SELECT (SELECT string_agg(concat_ws(':', f.operation, f.rule), ' ')
                  FROM core.listing_flag f WHERE f.listing_id = l.id) AS flags,
               {LISTING}
         WHERE EXISTS (SELECT 1 FROM core.listing_flag f WHERE f.listing_id = l.id)
         ORDER BY md5(l.public_id::text) LIMIT 100""",
    "unflagged": f"""
        SELECT '' AS flags, {LISTING}
         WHERE NOT EXISTS (SELECT 1 FROM core.listing_flag f WHERE f.listing_id = l.id)
         ORDER BY md5(l.public_id::text) LIMIT 100""",
    "matches": f"""
        WITH picked AS (
             SELECT id FROM core.property ORDER BY md5(public_id::text) LIMIT 100)
        SELECT l.property_id AS property, {LISTING}
          JOIN picked ON picked.id = l.property_id
         ORDER BY l.property_id, l.id""",
}


def sample(url: str, directory: Path) -> list[Path]:
    """Write the files. One that exists is kept: it may hold verdicts."""
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    with psycopg.connect(url) as connection:
        for name, query in SAMPLES.items():
            path = directory / f"{name}.csv"
            if path.exists():
                continue
            cursor = connection.execute(query)
            assert cursor.description is not None
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["verdict"] + [c.name for c in cursor.description])
                writer.writerows(["", *row] for row in cursor)
            written.append(path)
    return written


def score(path: Path) -> dict[str, Any]:
    """How many rows were judged, and the share judged right."""
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    # A match is one verdict per property, on any of its rows.
    judged: dict[str, str] = {}
    for number, row in enumerate(rows):
        verdict = row["verdict"].strip().lower()
        if verdict in ("y", "n"):
            key = row.get("property") or str(number)
            judged[key] = "n" if judged.get(key) == "n" else verdict
    right = sum(verdict == "y" for verdict in judged.values())
    return {"judged": len(judged), "right": right / len(judged) if judged else None}
