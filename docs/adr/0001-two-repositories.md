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
