# 0001. Two repositories

Date: 2026-12-27. Status: accepted.

## Context

The pipeline and API share a schema and migrations. The website shares only the
API contract and the release files.

## Decision

`cuadra-api` holds the pipeline and the API. `cuadra-web` holds the website.
`cuadra-api` commits `openapi.json`, and `cuadra-web` generates its types from it.

## Consequences

Each repository has a simpler toolchain and its own deploy. A change to the
contract takes two commits, so the API must stay backward compatible within `v1`.

Note, 2026-12-30: the website's types are written by hand for now, because the
generator does not yet work with TypeScript 6.
