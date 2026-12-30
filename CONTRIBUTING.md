# Contributing

This is a personal project. Bug reports and small fixes are welcome; please open
an issue before a larger change.

- Set up as in the [README](README.md#quick-start); the checks are in
  [docs/PIPELINE.md](docs/PIPELINE.md#development-checks) and CI runs them.
- `api` and `pipeline` never import each other. A change to a route or model
  needs `uv run python -m cuadra.api openapi > openapi.json`.
- Add each dependency to the group that uses it.
- The repository is public: never commit `.env`, keys, raw portal responses, or
  anything with a name or phone number, test fixtures included.

To have a listing removed, do not open an issue: see
[docs/REMOVAL.md](docs/REMOVAL.md).
