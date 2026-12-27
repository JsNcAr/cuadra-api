# Cuadra API

Bogota apartment prices, listing by listing: the data pipeline and the public API
behind Cuadra. The website lives in
[cuadra-web](https://github.com/JsNcAr/cuadra-web).

**Status:** skeleton (milestone M0 of the [roadmap](docs/ROADMAP.md)). Nothing
is collected yet.

## Development

Python 3.15 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run pytest
```

Lint and type commands are in [AGENTS.md](AGENTS.md).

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

## Licence

- Code: [MIT](LICENSE).
- Data: [CC BY-NC-SA 4.0](LICENSE-DATA). Free to use and share with
  attribution, not for commercial use, and adaptations keep the same licence.
