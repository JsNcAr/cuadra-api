"""Everything derived from the stored listings, recomputed in one transaction."""

import logging
from typing import Any

import psycopg

from ..geo.assign import assign
from .conflicts import note
from .flags import flag
from .matching import match

logger = logging.getLogger(__name__)


def enrich(
    url: str,
    rules: dict[str, Any],
    matching: dict[str, Any],
    conflicts: dict[str, Any],
) -> None:
    with psycopg.connect(url) as connection, connection.cursor() as cursor:
        assign(cursor)
        logger.info("zones and distances assigned")
        logger.info("%d listings with conflicting data", note(cursor, conflicts))
        logger.info("%d flags", flag(cursor, rules))
        logger.info("%d properties with more than one listing", match(cursor, matching))
