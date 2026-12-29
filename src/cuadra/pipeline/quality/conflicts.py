"""
Fields our sources disagree about. The published value stays as it is; the name
of the field is listed so that a reader knows to check it.

Descriptions are private and only read here; no text from them is published.
"""

import re
import tomllib
from pathlib import Path
from typing import Any

import psycopg

STRATUM = re.compile(r"\bestrato\s*:?\s*([1-6])\b", re.IGNORECASE)
PARKING = re.compile(
    r"\b([1-4])\s+(?:parqueaderos?|garajes?)\b(?!\s+(?:de\s+)?(?:visitante|comunal))",
    re.IGNORECASE,
)


def load_rules(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)


def _contradicted(pattern: re.Pattern[str], text: str, value: int | None) -> bool:
    """The text states one number, and it is not the field's."""
    stated = {int(number) for number in pattern.findall(text)}
    return value is not None and len(stated) == 1 and value not in stated


def find(
    stratum: int | None,
    stratum_reported: int | None,
    stratum_official: int | None,
    parking_spaces: int | None,
    description: str | None,
    rules: dict[str, Any],
) -> list[str]:
    text = (description or "") if rules["check_description"] else ""
    off_the_map = (
        stratum_reported is not None
        and stratum_official is not None
        and abs(stratum_reported - stratum_official) >= rules["stratum_gap"]
    )
    found = []
    if _contradicted(PARKING, text, parking_spaces):
        found.append("parking_spaces")
    if off_the_map or _contradicted(STRATUM, text, stratum):
        found.append("stratum")
    return found


def note(cursor: psycopg.Cursor[Any], rules: dict[str, Any]) -> int:
    """Replace every listing's conflicts. Returns how many listings have any."""
    cursor.execute("""
        SELECT l.id, l.stratum, l.stratum_reported, l.stratum_official,
               l.parking_spaces, d.description
          FROM core.listing l
          LEFT JOIN private.listing_detail d ON d.listing_id = l.id
        """)
    changes = []
    for listing_id, stratum, reported, official, parking, text in cursor.fetchall():
        found = find(stratum, reported, official, parking, text, rules)
        if found:
            changes.append((found, listing_id))
    cursor.execute(
        "UPDATE core.listing SET data_conflicts = '{}' WHERE data_conflicts <> '{}'"
    )
    cursor.executemany(
        "UPDATE core.listing SET data_conflicts = %s WHERE id = %s", changes
    )
    return len(changes)
