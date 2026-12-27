# Guidelines for cuadra-api

Data pipeline and public API for Bogota apartment listings. uv, Python 3.15.
Read `docs/ROADMAP.md` for what comes next.

## Rules

- `api` and `pipeline` import `core` and never each other
  (`tests/test_boundaries.py`).
- Dependencies go in the group that uses them: `uv add --group api` or
  `--group pipeline`. Only what both use is a main dependency.
- The repository is public. Never commit `.env`, keys, raw portal responses or
  anything with a name or phone number in it, fixtures included.
- No emojis or em-dashes in code or docs. Do not guess APIs or versions.

## Commands

```sh
uv sync
docker compose up -d --wait   # database tests need it, and .env
uv run python -X warn_default_encoding -m pytest
uv run black src tests migrations && uv run flake8 src tests migrations
uv run mypy
uv run pip-audit --skip-editable
```
