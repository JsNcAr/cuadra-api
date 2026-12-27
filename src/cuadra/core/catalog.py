"""Amenities and attributes (config/catalog.toml)."""

import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Amenity:
    code: str
    category: str
    aliases: dict[str, tuple[str, ...]]  # source -> wordings


@dataclass(frozen=True)
class Attribute:
    key: str
    type: str
    public: bool
    description: str
    featured: str


@dataclass(frozen=True)
class Catalog:
    amenities: tuple[Amenity, ...]
    attributes: tuple[Attribute, ...]

    def codes(self, source: str) -> dict[str, frozenset[str]]:
        """A portal's wording -> the amenity codes it stands for."""
        found: dict[str, set[str]] = {}
        for amenity in self.amenities:
            for wording in amenity.aliases.get(source, ()):
                found.setdefault(wording, set()).add(amenity.code)
        return {wording: frozenset(codes) for wording, codes in found.items()}


def load_catalog(path: Path) -> Catalog:
    with path.open("rb") as file:
        data = tomllib.load(file)
    return Catalog(
        tuple(
            Amenity(
                entry["code"],
                entry["category"],
                {
                    source: tuple(entry.get(source, ()))
                    for source in ("fincaraiz", "metrocuadrado")
                },
            )
            for entry in data["amenity"]
        ),
        tuple(Attribute(**entry) for entry in data["attribute"]),
    )
