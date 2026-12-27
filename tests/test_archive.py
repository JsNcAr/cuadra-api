"""Run records, the raw archive and the source lock."""

import json
from pathlib import Path
from typing import Any

import pytest

from cuadra.pipeline.archive import Run, read_responses, source_lock


def record(run: Run) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(
        (run.directory / "run.json").read_text(encoding="utf-8")
    )
    return result


def fill(run: Run, sale: int, rent: int, total: int = 100) -> None:
    for operation, found in (("sale", sale), ("rent", rent)):
        run.operations[operation].portal_total = total
        run.operations[operation].listing_ids = {str(n) for n in range(found)}


def test_record_exists_from_the_start(tmp_path: Path) -> None:
    run = Run(tmp_path, "fincaraiz")
    assert record(run)["status"] == "running"
    assert record(run)["finished_at"] is None


def test_responses_are_stored_and_read_back_in_order(tmp_path: Path) -> None:
    run = Run(tmp_path, "fincaraiz")
    run.save("https://example.test/1", 200, "primero \u00e1")
    run.save("https://example.test/2", 500, "segundo")
    stored = list(read_responses(run.directory))
    assert [(r.status, r.body) for r in stored] == [
        (200, "primero \u00e1"),
        (500, "segundo"),
    ]


@pytest.mark.parametrize(
    ("sale", "rent", "status"),
    [(100, 98, "complete"), (100, 97, "partial"), (0, 0, "failed")],
)
def test_status_follows_the_share_of_the_portal_total(
    tmp_path: Path, sale: int, rent: int, status: str
) -> None:
    run = Run(tmp_path, "fincaraiz")
    fill(run, sale, rent)
    assert run.finish() == status
    assert record(run)["status"] == status


def test_errors_interruption_and_trial_runs_are_never_complete(
    tmp_path: Path,
) -> None:
    for name in ("errors", "interrupted", "limited"):
        run = Run(tmp_path / name, "fincaraiz", limited=name == "limited")
        fill(run, 100, 100)
        if name == "errors":
            run.errors.append("timeout")
        assert run.finish(interrupted=name == "interrupted") == "partial", name


def test_only_one_crawl_per_source(tmp_path: Path) -> None:
    with source_lock(tmp_path, "fincaraiz"):
        with source_lock(tmp_path, "metrocuadrado"):
            pass
        with pytest.raises(RuntimeError, match="already running"):
            with source_lock(tmp_path, "fincaraiz"):
                pass
