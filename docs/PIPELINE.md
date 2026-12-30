# Running the pipeline

From nothing to a served release. Run every command from the repository root,
after the [quick start](../README.md#quick-start).

```mermaid
flowchart LR
    crawl --> load --> release --> import
    layers[layers fetch and load] --> release
```

## Settings

`.env`, from `.env.example`:

| Variable | Meaning |
|---|---|
| `CUADRA_DB_PASSWORD`, `DATABASE_URL` | The home database |
| `CUADRA_API_DATABASE_URL` | The database the API serves from |
| `METROCUADRADO_API_KEY` | The key Metrocuadrado's website sends to its search ([data sources](DATA_SOURCES.md)) |
| `CUADRA_DATA_DIR` | Where crawls and releases go; default `data/` |
| `CUADRA_TEST_DATABASE_URL` | A server where tests may create databases; unset, those tests are skipped |

## 1. Prepare, once

```sh
docker compose up -d --wait
uv run python -m cuadra.pipeline upgrade        # create or update the tables
uv run python -m cuadra.pipeline layers fetch   # download the map layers
uv run python -m cuadra.pipeline layers load    # import them
docker compose exec db createdb -U cuadra cuadra_api
```

Fetch the layers again only when you want newer boundaries or places.

## 2. Collect, weekly

```sh
uv run python -m cuadra.pipeline crawl fincaraiz       # about 30 minutes
uv run python -m cuadra.pipeline crawl metrocuadrado   # about 15 minutes
```

Crawls make at most one request a second to each portal. Every response is saved
under `data/raw/<source>/<run>/` before it is parsed, with a `run.json` record.
A run is `complete` when it saw at least 98% of the portal's own total with no
failed request. Exit code: 0 complete, 1 partial, 2 failed.

- `--max-pages 3` makes a short trial run.
- `recount <run directory>` parses a stored run again without the network.

**The raw archive holds contact details.** `data/` is never committed. History
cannot be crawled again, so back it up.

## 3. Load

```sh
uv run python -m cuadra.pipeline load
```

Loads every run not yet loaded, and can be repeated. Values outside
`config/quarantine.toml` are listed, with the reason, in `private.quarantine`.
Amenity wordings are in `config/catalog.toml`.

To rebuild the database from the archive: `docker compose down -v`, then repeat
the steps. Listings and their public IDs come out the same.

## 4. Release

```sh
uv run python -m cuadra.pipeline release bogota-2027-01
```

This enriches the data (zones, distances, flags, conflicts, matching) and writes
`data/releases/bogota-2027-01/`.

- A release is never rebuilt. A correction is `bogota-2027-01-r2`.
- The **quality gate** blocks a release that differs too much from the last one,
  for example with 30% fewer adverts from a source
  ([config/release.toml](../config/release.toml)). Read the reasons; if they are
  expected, add `--override "why"`.

To check flags and matching by hand: `labels sample` writes CSV files to
`data/labels/`; put `y` or `n` in `verdict` and run `labels score`.

## 5. Serve

```sh
uv run --env-file .env python -m cuadra.api import data/releases
uv run --env-file .env uvicorn --factory cuadra.api.main:create_app
```

`import` loads the newest release, writes `latest.json` for the website and
**deletes older builds of the same month** in that folder, so on a server point
it at the server's copy. Open http://127.0.0.1:8000/api/v1/docs.

## Removal requests

`suppress <source> <external_id>` records one; `redact` writes new builds without
it. Steps: [REMOVAL.md](REMOVAL.md).

## Rules that can be changed

| File | Holds |
|---|---|
| `config/quarantine.toml` | Values too wrong to load |
| `config/outliers.toml` | When a listing is flagged |
| `config/conflicts.toml` | When sources are said to disagree |
| `config/matching.toml` | When two adverts are the same home |
| `config/release.toml` | Minimum sample, quality gate |
| `config/layers.toml` | Where map layers come from |
| `config/catalog.toml` | Portal wordings for amenities |

## Development checks

```sh
uv run python -X warn_default_encoding -m pytest
uv run black src tests migrations && uv run flake8 src tests migrations
uv run mypy
uv run pip-audit --skip-editable
```
