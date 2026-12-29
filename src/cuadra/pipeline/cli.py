"""
Command line of the pipeline.

    uv run python -m cuadra.pipeline crawl fincaraiz
    uv run python -m cuadra.pipeline crawl metrocuadrado
    uv run python -m cuadra.pipeline recount data/raw/fincaraiz/<run_id>
    uv run python -m cuadra.pipeline upgrade     # create or update the database
    uv run python -m cuadra.pipeline load        # load stored runs into it
    uv run python -m cuadra.pipeline layers fetch   # download the map layers
    uv run python -m cuadra.pipeline layers load    # import them
    uv run python -m cuadra.pipeline enrich      # zones, distances, flags, matches
    uv run python -m cuadra.pipeline labels sample  # CSV files to check by hand
    uv run python -m cuadra.pipeline release bogota-2027-01
    uv run python -m cuadra.pipeline suppress fincaraiz <external_id>
    uv run python -m cuadra.pipeline redact      # take them out of built releases

`--max-pages` makes a short trial run, recorded as partial.
"""

import argparse
import json
import logging
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from dotenv import find_dotenv, load_dotenv
from scrapy.crawler import CrawlerProcess

from cuadra.core.catalog import load_catalog
from cuadra.core.limits import load_limits
from cuadra.core.settings import CONFIG_DIR, database_url

from .archive import Run, read_responses, source_lock
from .collect import fincaraiz, metrocuadrado
from .collect.base import PortalSpider, crawl_settings
from .db.load import load_all
from .geo.layers import fetch, import_all, load_layers
from .quality import labels
from .quality.conflicts import load_rules as load_conflict_rules
from .quality.enrich import enrich
from .quality.flags import load_rules
from .quality.matching import load_rules as load_matching_rules
from .release import suppression
from .release.build import Blocked, build, containing, redact

SOURCES: dict[str, tuple[type[PortalSpider], str]] = {
    "fincaraiz": (fincaraiz.FincaraizSpider, fincaraiz.BASE_URL),
    "metrocuadrado": (metrocuadrado.MetrocuadradoSpider, metrocuadrado.BASE_URL),
}


def crawl(
    source: str, data_dir: Path, max_pages: int | None, base_url: str | None
) -> str:
    """Run one spider and return the status of the run."""
    spider, default_url = SOURCES[source]
    arguments: dict[str, Any] = {}
    if source == "metrocuadrado":
        key = os.getenv("METROCUADRADO_API_KEY")
        if not key:
            raise SystemExit("METROCUADRADO_API_KEY is not set; see .env.example")
        arguments["api_key"] = key

    with source_lock(data_dir, source):
        run = Run(data_dir, source, limited=max_pages is not None)
        process = CrawlerProcess(crawl_settings())
        crawler = process.create_crawler(spider)
        process.crawl(
            crawler,
            run=run,
            base_url=base_url or default_url,
            max_pages=max_pages,
            **arguments,
        )
        process.start()
        # Anything but "finished" means Ctrl+C, a signal or an engine error.
        stats = crawler.stats
        reason = stats.get_value("finish_reason") if stats else None
        status = run.finish(interrupted=reason != "finished")
    print((run.directory / "run.json").read_text(encoding="utf-8"))
    return status


def recount(run_directory: Path) -> dict[str, int]:
    """Parse a stored run again, with no network access (FR-04)."""
    record = json.loads((run_directory / "run.json").read_text(encoding="utf-8"))
    parsers: dict[
        str, Callable[[str], fincaraiz.SearchPage | metrocuadrado.SearchResult]
    ] = {
        "fincaraiz": fincaraiz.parse_search,
        "metrocuadrado": metrocuadrado.parse_search,
    }
    parse = parsers[record["source"]]
    ids: dict[str, set[str]] = {"sale": set(), "rent": set()}
    for response in read_responses(run_directory):
        if response.status != 200:
            continue
        rent = "arriendo" in response.url
        ids["rent" if rent else "sale"].update(parse(response.body).ids)
    return {operation: len(found) for operation, found in ids.items()}


def upgrade(url: str) -> None:
    """Create or update the home database (alembic.ini, in the repository)."""
    config = Config("alembic.ini")
    config.attributes["url"] = url
    command.upgrade(config, "head")


def _enrich(url: str) -> None:
    enrich(
        url,
        load_rules(CONFIG_DIR / "outliers.toml"),
        load_matching_rules(CONFIG_DIR / "matching.toml"),
        load_conflict_rules(CONFIG_DIR / "conflicts.toml"),
    )


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv(find_dotenv(usecwd=True))
    parser = argparse.ArgumentParser(prog="python -m cuadra.pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    crawl_command = commands.add_parser("crawl", help="collect one source")
    crawl_command.add_argument("source", choices=SOURCES)
    crawl_command.add_argument("--max-pages", type=int)
    crawl_command.add_argument("--base-url", help="for tests against a local server")
    crawl_command.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.getenv("CUADRA_DATA_DIR") or "data"),
    )
    recount_command = commands.add_parser("recount", help="re-parse a stored run")
    recount_command.add_argument("run_directory", type=Path)
    commands.add_parser("upgrade", help="create or update the database")
    load_command = commands.add_parser("load", help="load stored runs")
    load_command.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.getenv("CUADRA_DATA_DIR") or "data"),
    )
    commands.add_parser("enrich", help="recompute zones, distances, flags, matches")
    layers_command = commands.add_parser("layers", help="map layers")
    layers_command.add_argument("action", choices=["fetch", "load"])
    labels_command = commands.add_parser("labels", help="hand-labelled samples")
    labels_command.add_argument("action", choices=["sample", "score"])
    release_command = commands.add_parser("release", help="build a release")
    release_command.add_argument("name", help="bogota-YYYY-MM, or -r2 and up")
    release_command.add_argument(
        "--override", metavar="REASON", help="build despite the quality gate"
    )
    suppress_command = commands.add_parser("suppress", help="removal request")
    suppress_command.add_argument("source", choices=suppression.SOURCES)
    suppress_command.add_argument("external_id")
    suppress_command.add_argument("--note", default="")
    redact_command = commands.add_parser(
        "redact", help="take suppressed listings out of built releases"
    )
    for command_parser in (
        redact_command,
        layers_command,
        labels_command,
        release_command,
        suppress_command,
    ):
        command_parser.add_argument(
            "--data-dir",
            type=Path,
            default=Path(os.getenv("CUADRA_DATA_DIR") or "data"),
        )
    args = parser.parse_args(argv)

    if args.command == "recount":
        print(json.dumps(recount(args.run_directory)))
        return 0
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "enrich":
        _enrich(database_url())
        return 0
    if args.command == "layers":
        layers = load_layers(CONFIG_DIR / "layers.toml")
        if args.action == "fetch":
            fetch(layers, args.data_dir)
        else:
            import_all(database_url(), layers, args.data_dir)
        return 0
    if args.command == "labels":
        directory = args.data_dir / "labels"
        if args.action == "sample":
            for path in labels.sample(database_url(), directory):
                print(path)
        else:
            for path in sorted(directory.glob("*.csv")):
                print(path.name, labels.score(path))
        return 0
    if args.command == "release":
        url = database_url()
        _enrich(url)
        try:
            build(
                url,
                args.name,
                args.data_dir,
                CONFIG_DIR / "release.toml",
                override=args.override,
            )
        except Blocked as blocked:
            print("blocked, nothing written:", *blocked.reasons, sep="\n  ")
            return 1
        return 0
    if args.command == "suppress":
        suppression.add(args.data_dir, args.source, args.external_id, args.note)
        held = containing(args.data_dir, args.source, args.external_id)
        print("recorded; the next release leaves it out")
        if held:
            print("releases that hold it, to replace with `redact`:", *held)
        return 0
    if args.command == "redact":
        for path in redact(args.data_dir):
            print("built", path)
        return 0
    if args.command == "upgrade":
        upgrade(database_url())
        return 0
    if args.command == "load":
        load_all(
            database_url(),
            args.data_dir,
            load_catalog(CONFIG_DIR / "catalog.toml"),
            load_limits(CONFIG_DIR / "quarantine.toml"),
        )
        return 0
    status = crawl(args.source, args.data_dir, args.max_pages, args.base_url)
    return {"complete": 0, "partial": 1, "failed": 2}[status]
