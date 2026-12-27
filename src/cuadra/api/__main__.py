"""
python -m cuadra.api import data/releases   # serve the newest release
python -m cuadra.api openapi > openapi.json
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from .importer import import_releases
from .main import create_app
from .settings import Settings, load_settings


def openapi_document() -> str:
    """The contract, the same whatever the environment."""
    document = create_app(Settings(database_url="")).openapi()
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m cuadra.api")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("import", help="load the newest release")
    command.add_argument("directory", type=Path, help="holds bogota-* releases")
    commands.add_parser("openapi", help="print the OpenAPI document")
    args = parser.parse_args()
    if args.command == "openapi":
        sys.stdout.write(openapi_document())
        return 0
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    import_releases(load_settings().database_url, args.directory)
    return 0


if __name__ == "__main__":
    sys.exit(main())
