"""Deployment files take their names and paths from the operator."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/render_deploy.py"


def run(env: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--env", str(env), "--output", str(output)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={},
    )


def test_the_example_fills_every_template(tmp_path: Path) -> None:
    done = run(ROOT / "deploy/deploy.env.example", tmp_path)
    assert done.returncode == 0, done.stderr
    unit = (tmp_path / "cuadra-api.service").read_text(encoding="utf-8")
    assert "User=cuadra\n" in unit and "--port 8000" in unit
    caddy = (tmp_path / "Caddyfile").read_text(encoding="utf-8")
    assert "root * /var/lib/cuadra/releases\n" in caddy
    assert "${" not in unit + caddy


def test_nothing_is_assumed(tmp_path: Path) -> None:
    done = run(tmp_path / "none.env", tmp_path / "out")
    assert done.returncode == 1
    assert "not set: CUADRA_USER" in done.stderr
