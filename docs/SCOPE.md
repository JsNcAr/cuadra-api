# Scope

Status: accepted, 2026-12-27; updated 2026-12-29.

## Problem

Public figures on Bogota apartment prices are mostly aggregates by zone. They do
not show individual listings, how a price changed, or how long it stayed up.
Cuadra collects listings, keeps their history and publishes them.

## Purpose and audience

Help people looking for a home find one and see what similar homes cost, and
show the author's work. Updated 2026-12-29. Its readers:

1. People looking for a home, renting first, who follow links to the portals.
2. Portfolio visitors: the code, the documents and the live site.
3. People analysing the Bogota market who want listing-level data.

## In the first release (v0.1)

- Apartments in urban Bogota, for sale and for rent.
- Two sources: Fincaraiz and Metrocuadrado.
- Weekly collection with price history.
- Enrichment with localidad, barrio, estrato and distance to TransMilenio, parks
  and malls.
- A read-only API with listings, one listing with its history, zones and market
  aggregates.
- Downloadable release files with the full listing data.
- GeoJSON of prices by barrio and localidad, for the map on the website.

The website is part of the project and has its own documents in `cuadra-web`.

## Later

Ciencuadras and Habi; Metro line 1; a longer mall list; rental yield; price models;
the April 2025 listings as a separate historical category (FR-27);
importing the 2023-2024 datasets.

## Out of scope

Houses and commercial property, other cities, user accounts, writing through the
API, real-time data, valuations of a property a user describes.

## Done means

Scheduling (FR-03) is the last step. Until it exists, start the crawls by hand
every week, so history still accumulates.

- Four consecutive weekly crawls of both sources completed without manual fixes.
- One release built, reviewed by hand and imported on the server.
- Every `Must` requirement in [REQUIREMENTS.md](REQUIREMENTS.md) passes its check.

## Constraints and risks

| Constraint or risk | Response |
|---|---|
| One developer | Few moving parts; no requirement without a check |
| Portals change their pages | Raw archive, parser tests, release blocking |
| Portals block the crawler | Low request rate; crawl from home |
| A portal asks for removal | Take the project or its data down |
| History starts at the first crawl | Start crawling as early as possible |
