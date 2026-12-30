# Files for the website

What each release holds for `cuadra-web` (FR-51 to FR-53), written by
`pipeline/release/webfiles.py`. Every JSON and GeoJSON file of the website has a
`.gz` copy beside it, which Caddy sends to clients that accept it.

## `map_rent.json`, `map_sale.json`

Every advert of the release that has a price for the operation.

| Field | Meaning |
|---|---|
| `format` | 1. It changes when a reader of the old format would break |
| `release`, `operation`, `rows` | Which data this is, and its number of adverts |
| `links_per_file` | Rows in each link file |
| `localidades`, `barrios` | `[code, name]` pairs that the columns point into |
| `amenities` | Amenity codes, one per bit |
| `columns` | One list per value, all `rows` long |

| Column | Meaning |
|---|---|
| `group` | 0, or a number shared by the adverts of one home |
| `lat`, `lon` | In 1/100000 of a degree, each **as the difference from the last value present**. `null` when unknown |
| `price` | COP: monthly rent without the admin fee, or sale price |
| `admin_fee` | COP per month, or `null` when not stated |
| `area` | m², or `null` |
| `bedrooms`, `bathrooms`, `parking`, `stratum` | Or `null` |
| `localidad`, `barrio` | Index into the lists above, or `null` |
| `station_m` | Metres to the nearest TransMilenio station, or `null` |
| `amenities` | Bits. Test bit `i` with `Math.floor(x / 2 ** i) % 2`: there can be more than 32 |
| `first_seen` | Days since 1970-01-01 |
| `active` | 1 if the portal showed this offer at the last crawl |
| `flagged` | 1 if a quality flag applies to this operation |

Rows are sorted by barrio, then position, which makes the file much smaller.

## Figures from the map file

To get the same figures as `market_*`:

1. Keep rows that are active, not flagged, with a price and an area.
2. Take the median of each home's adverts (rows that share `group`; a row with 0
   is its own home).
3. Take the median over the homes, of price or of price per m² (price / area).
4. Show nothing below `min_sample` homes (`metadata.json`).

## `links_{operation}_{n}.json`

Identifiers and portal links, `links_per_file` rows each, in the map file's row
order. Row `i` is in file `n = i // links_per_file`, at `i - first_row`.

```json
{"release": "…", "operation": "rent", "first_row": 0, "id": ["…"], "url": ["…"]}
```

## `latest.json`

Beside the release folders, written by `python -m cuadra.api import` once the
release is served: `{"release": "bogota-2027-01", "built_at": "…"}`.

## Sizes

Release `bogota-2026-12-r2`, compressed: rent map 217 KB, sale map 632 KB, one
link file about 160 KB.
