"""Release names and order, shared by the builder and the importer."""

import re
from pathlib import Path

NAME = re.compile(r"bogota-(\d{4}-(?:0[1-9]|1[0-2]))(?:-r([2-9]|[1-9]\d+))?")


def month_revision(name: str) -> tuple[str, int]:
    """bogota-2027-01-r2 -> ("2027-01", 2). Releases sort by this."""
    match = NAME.fullmatch(name)
    if not match:
        raise ValueError(f"not a release name: {name}")
    return match[1], int(match[2] or 1)


def releases(directory: Path) -> list[Path]:
    """Complete releases in a directory, oldest first."""
    found = [
        path
        for path in directory.glob("bogota-*")
        if NAME.fullmatch(path.name) and (path / "metadata.json").exists()
    ]
    return sorted(found, key=lambda path: month_revision(path.name))
