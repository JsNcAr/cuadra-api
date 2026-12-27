"""`api` and `pipeline` both use `core` and never each other (ADR 0001)."""

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parent.parent / "src"

FORBIDDEN = {
    "core": ("cuadra.api", "cuadra.pipeline"),
    "api": ("cuadra.pipeline",),
    "pipeline": ("cuadra.api",),
}


def imported_modules(code: str, package: str) -> set[str]:
    """Absolute names a module imports. `package` resolves relative imports."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = package.split(".")
            base = parts[: len(parts) - node.level + 1] if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return names


def violations(code: str, package: str, forbidden: tuple[str, ...]) -> list[str]:
    return sorted(
        name
        for name in imported_modules(code, package)
        if any(name == ban or name.startswith(f"{ban}.") for ban in forbidden)
    )


@pytest.mark.parametrize("side", FORBIDDEN)
def test_side_does_not_import_the_other(side: str) -> None:
    files = sorted((SOURCE / "cuadra" / side).rglob("*.py"))
    assert files, f"no source found for {side}"
    found = {
        str(path.relative_to(SOURCE)): bad
        for path in files
        if (
            bad := violations(
                path.read_text(encoding="utf-8"),
                ".".join(path.relative_to(SOURCE).parts[:-1]),
                FORBIDDEN[side],
            )
        )
    }
    assert not found


@pytest.mark.parametrize(
    "code",
    [
        "import cuadra.pipeline",
        "import cuadra.pipeline.spiders as s",
        "from cuadra import pipeline",
        "from cuadra.pipeline.geo import join",
        "from .. import pipeline",
        "from ..pipeline import geo",
        "def late():\n    import cuadra.pipeline",
    ],
)
def test_the_check_catches_each_import_form(code: str) -> None:
    assert violations(code, "cuadra.api", FORBIDDEN["api"])


def test_the_check_allows_core() -> None:
    code = "from ..core import config\nfrom . import routes\nimport cuadra.core"
    assert not violations(code, "cuadra.api", FORBIDDEN["api"])
