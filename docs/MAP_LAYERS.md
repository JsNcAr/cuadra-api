# Map layers

Checked 2026-12-27. "Portal" is <https://datosabiertos.bogota.gov.co/dataset/>
followed by the dataset name.

## Where the old layers came from

| Layer | Origin | Today |
|---|---|---|
| barrios (3,871) | [Lab Urbano](https://bogota-laburbano.opendatasoft.com/explore/dataset/barrios_prueba/), dated 2016 | gone (404) |
| localidades | portal `localidad-bogota-d-c` | available |
| TransMilenio stations | TransMilenio open data and `gis.transmilenio.gov.co` | newer dataset |
| parks | IDRD sports directory, portal `depor2023` | better layer exists |
| malls (42) | [Kaggle `erik172/bogota-shopping-malls`](https://www.kaggle.com/datasets/erik172/bogota-shopping-malls), Apache 2.0 | available |
| SITP stops | portal `paraderos-zonales-del-sitp` | stale (2022) |
| estrato by block | not used before | new |

Origins come from `data/external/README.MD` in the old project and its
upstream. The parks link to `depor2023` is inferred from the file name and park
names. The mall and park files are only in the upstream repository.

## Chosen layers

| Cuadra layer | Portal dataset | Features | Updated | Licence | CRS |
|---|---|---|---|---|---|
| localidad | `localidad-bogota-d-c` | 20 | 2022-08 | CC BY 4.0 | 4686 |
| barrio | `sector-catastral` | 1,230 | 2026-12 | CC BY 4.0 | CRS84 |
| estrato block | `estratificacion-para-bogota` | 44,260 | 2025-11 | CC BY 4.0 | local, see below |
| transmilenio | `estaciones-troncales-de-transmilenio1` | 309, 152 operating | 2026-10 | CC BY 4.0 | CRS84 |
| park | `sistema-distrital-de-parques-y-escenarios-publicos-deportivos` | 5,308 | 2026-08 | CC BY 4.0 | 4686 |
| metro line 1 | `estaciones-de-la-primera-linea-del-metro-de-bogota` | 16, all under construction | 2026-12 | CC BY 4.0 | 4326 |

Their addresses and fields are in [config/layers.toml](../config/layers.toml).
Downloads are kept by date in `data/layers/`, and that date is the version
stored with the layer. Metro line 1 is not imported yet.

## Tested with the April listings

| Check | Result |
|---|---|
| Listings with a localidad | 19,067 of 19,067, all equal to the old value |
| Listings with a catastral sector | 19,067 of 19,067 |
| Listings with an official estrato | 18,295 (96%) |
| Official estrato equals the portal's | 15,840 of 18,289 (87%); within one level, 98% |

## Notes for the importer

- **Barrio changes meaning.** Catastral sectors are larger than the old polygons
  and have their own codes and names. **Decided:** they are Cuadra's barrios. It is the official layer and still
  maintained. Old and new barrio figures are not comparable, so compute April
  again from coordinates.
- `SCATIPO` separates sector types (1,000 are type 0, probably urban). Confirm
  the codes.
- **Estrato** is by city block. Its projection is a local one with no EPSG code
  in the file: `+proj=tmerc +lat_0=4.680486111 +lon_0=-74.14659167 +k=1
  +x_0=92334.879 +y_0=109320.965 +a=6380687 +rf=298.257222101 +units=m`.
  Estrato 0 means none. Join to the nearest block within about 40 m, since
  points often fall in the street.
- `localidad` and `estrato` download as Esri JSON, not GeoJSON.
- **TransMilenio:** keep `esta_oper = 1`. The code has no published meaning; this
  reading comes from the station names, where 2 covers planned lines.
- **Parks:** all 5,308 count, as distance to the polygon. Most are neighbourhood
  (3,513) or pocket parks (1,647), so keep the park type to allow a narrower
  measure later. The layer also holds a few proposed parks and sports venues.

## Malls

| Option | Count | Licence | Note |
|---|---|---|---|
| Builker list (Kaggle) | 42 | Apache 2.0 | same as before, main malls only, 2024 |
| OpenStreetMap `shop=mall` | 243 | ODbL | current, includes small arcades; ODbL has share-alike terms |
| portal `gran-centro-comercial-bogota-d-c` | 45 | CC BY 4.0 | from 2021, no names |

**Decided:** start with the Builker list, for comparability. We intend to expand
it in the future to cover more malls. OpenStreetMap is the main candidate. A
longer list changes `distance_m`, so record the layer version and recompute.
