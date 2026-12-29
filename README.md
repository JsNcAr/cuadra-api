# Cuadra API

Bogota apartment prices, listing by listing: the data pipeline and the public API
behind Cuadra. The website lives in
[cuadra-web](https://github.com/JsNcAr/cuadra-web).

**Status:** collecting and storing (milestone M2 of the [roadmap](docs/ROADMAP.md)). Nothing
is published yet.

## Development

Python 3.15 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run pytest
```

Lint and type commands are in [AGENTS.md](AGENTS.md).

## Collecting

Run from the repository root, once a week per source. Metrocuadrado needs
`METROCUADRADO_API_KEY` in `.env` (see `.env.example`).

```sh
uv run python -m cuadra.pipeline crawl fincaraiz
uv run python -m cuadra.pipeline crawl metrocuadrado
```

Every response is saved under `data/raw/<source>/<run>/` before it is parsed,
with a `run.json` record. The run is `complete` when it saw at least 98% of the
portal's own total with no failed request. The exit code is 0 for complete, 1
for partial and 2 for failed. Saved responses hold contact details, so `data/`
is never committed.

`--max-pages 3` makes a short trial run, and `recount <run directory>` parses a
stored run again without the network.

## Documents

| Document | Contents |
|---|---|
| [Scope](docs/SCOPE.md) | The problem, the first release and what is left out |
| [Requirements](docs/REQUIREMENTS.md) | Numbered functional and non-functional requirements |
| [Architecture](docs/ARCHITECTURE.md) | Draft design of the pipeline, database, releases and API |
| [Decisions](docs/adr/) | Architecture decision records |
| [Data sources](docs/DATA_SOURCES.md) | What each portal exposes, and its rules |
| [Data model](docs/DATA_MODEL.md) | Tables, diagrams, PostGIS and performance |
| [Data quality](docs/DATA_QUALITY.md) | Hard limits and outlier analysis |
| [Map layers](docs/MAP_LAYERS.md) | Where zones and places come from |
| [Roadmap](docs/ROADMAP.md) | Milestones, their order and exit checks |

## Database

PostgreSQL with PostGIS, in Docker, reachable from this machine only. Set
`CUADRA_DB_PASSWORD` and `DATABASE_URL` in `.env` first.

```sh
docker compose up -d --wait
uv run python -m cuadra.pipeline upgrade   # create or update the tables
uv run python -m cuadra.pipeline load      # load every run not yet loaded
```

`load` can be repeated. To rebuild from the raw archive, remove the volume with
`docker compose down -v` and run the three commands again: the listings and
their public IDs come out the same.

Values outside `config/quarantine.toml` are not loaded and are listed, with the
reason, in `private.quarantine`. Amenity wordings are in `config/catalog.toml`.

## Enrich

```sh
uv run python -m cuadra.pipeline layers fetch   # download the map layers
uv run python -m cuadra.pipeline layers load    # import them
uv run python -m cuadra.pipeline enrich         # zones, distances, flags, matches
```

Run `enrich` after each `load`; it recomputes everything. Layers change rarely:
fetch them again when you want newer ones.

To check the flags and matches by hand, `labels sample` writes CSV files to
`data/labels/`. Put `y` or `n` in the `verdict` column and run `labels score`.

## Release

```sh
uv run python -m cuadra.pipeline release bogota-2027-01
```

This runs `enrich` and writes `data/releases/bogota-2027-01/`. A release is never
rebuilt; a correction is `bogota-2027-01-r2`. If the quality gate blocks it,
read the reasons, then add `--override "why"` if they are expected.

For a removal request, run `suppress <source> <external_id>`. It names the
releases that hold the listing and need a `-r2` build.

## API

The server database holds one release and nothing else. Set
`CUADRA_API_DATABASE_URL` in `.env`, then:

```sh
docker compose exec db createdb -U cuadra cuadra_api   # once
set -a; . ./.env; set +a
uv run python -m cuadra.api import data/releases
uv run uvicorn --factory cuadra.api.main:create_app
```

The documentation is at `http://127.0.0.1:8000/api/v1/docs`, and the contract in
[openapi.json](openapi.json). After changing a route or a model, run
`uv run python -m cuadra.api openapi > openapi.json`.

`import` serves the newest release in the directory and **deletes older builds of
the same month**, so point it at the server's copy of the releases.

Deploying on your own server: [docs/DEPLOY.md](docs/DEPLOY.md). Removal requests:
[docs/REMOVAL.md](docs/REMOVAL.md).

## Licence

- Code: [MIT](LICENSE).
- Data: [CC BY-NC-SA 4.0](LICENSE-DATA). Free to use and share with
  attribution, not for commercial use, and adaptations keep the same licence.
