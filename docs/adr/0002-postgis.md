# 0002. PostgreSQL with PostGIS

Date: 2026-12-27. Status: accepted.

## Context

The original project used MongoDB. Cuadra needs price history, joins between
listings, properties and zones, and spatial queries.

## Decision

PostgreSQL with PostGIS, at home and on the server, with Alembic migrations.

## Consequences

Spatial joins and constraints live in the database. Source fields that do not fit
the schema survive only in the raw archive.
