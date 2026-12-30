# API

Read-only JSON over HTTP, under `/api/v1`. No key. The machine-readable contract
is [openapi.json](../openapi.json), and a running server shows it as a page at
`/api/v1/docs`.

## Endpoints

| Method and path | Returns |
|---|---|
| `GET /api/v1/listings` | Listings, filtered and paged |
| `GET /api/v1/listings/{id}` | One listing with its price history |
| `GET /api/v1/zones` | Localidad or barrio boundaries with figures, as GeoJSON |
| `GET /api/v1/market` | Price figures of the current release |
| `GET /api/v1/market/series` | Figures of one zone, one point per release |
| `GET /api/v1/releases` | Releases and their files, with checksums |
| `GET /health` | Whether a release is being served |

## Listings

| Parameter | Meaning |
|---|---|
| `operation` | `sale` or `rent` |
| `localidad`, `barrio` | Zone code, as in `/zones` |
| `min_price`, `max_price` | COP; need `operation`. Rent does not include the admin fee |
| `min_area`, `max_area` | m² |
| `bedrooms`, `bathrooms` | Count |
| `stratum` | 1 to 6 |
| `active` | Whether the portal showed it at the last crawl |
| `link` | A portal's link to an advert, or its code |
| `limit` | 1 to 100, default 50 |
| `cursor` | `next_cursor` of the previous page |

Listings are ordered by ID. To read them all, repeat with `cursor` until
`next_cursor` is null.

```sh
curl "http://127.0.0.1:8000/api/v1/listings?operation=rent&localidad=02&max_price=3000000&limit=1"
```

```json
{
  "release": "bogota-2026-12-r2",
  "data": [
    {
      "listing_id": "00135ac0-7e26-56d1-a925-1aa528c577d4",
      "source": "fincaraiz",
      "url": "https://www.fincaraiz.com.co/...",
      "rent_price_cop": 2800000,
      "admin_fee_cop": null,
      "area_m2": 60.0,
      "bedrooms": 2,
      "stratum": 3,
      "latitude": 4.6451141,
      "longitude": -74.0621389,
      "barrio": "CHAPINERO CENTRAL",
      "nearby": { "transmilenio": { "name": "Temporal Calle 57", "distance_m": 367 } },
      "is_active": true,
      "quality_flags": [],
      "data_conflicts": []
    }
  ],
  "next_cursor": "00135ac0-7e26-56d1-a925-1aa528c577d4"
}
```

The example is shortened; `openapi.json` lists every field. Notes:

- **Null means unknown**, never zero.
- `property_id` is shared by adverts of the same home.
- `quality_flags` names a rule, as `rule` or `sale:rule` / `rent:rule`; a flagged
  offer is left out of the figures.
- `data_conflicts` names fields the sources disagree about.
- `geo_precision` says how exact the point is.

## Market figures

`level` is `city` (default), `localidad` or `barrio`; `code`, `operation` and
`stratum` narrow it. Stratum 0 is all strata together.

```json
{
  "level": "localidad",
  "code": "02",
  "name": "CHAPINERO",
  "operation": "rent",
  "stratum": 0,
  "sample_size": 4646,
  "median_price_cop": 8025550,
  "median_price_m2_cop": 68489,
  "p25_price_m2_cop": 55000,
  "p75_price_m2_cop": 85185,
  "status": "ok"
}
```

`sample_size` counts homes, not adverts. Under 10 homes, `status` is
`small_sample` and the figures are null. Rent figures do not include the admin
fee.

## Behaviour

| Topic | Rule |
|---|---|
| Release | Every data response names the release it came from |
| Caching | `ETag` and `Cache-Control: public, max-age=3600`; send `If-None-Match` to get a 304 |
| Rate limit | 60 requests a minute per client; then 429 with `Retry-After` |
| CORS | Any origin may read |
| Compression | gzip |
| Tracing | `X-Request-ID` on every response |

## Errors

The body is `{"detail": "..."}`.

| Status | When |
|---|---|
| 404 | The listing is not in this release |
| 422 | A parameter is invalid, such as a price filter without `operation` |
| 429 | Over the rate limit |
| 503 | No release is loaded |

## Compatibility

Changes within `v1` only add fields and parameters. CI fails if `openapi.json`
does not match the code.
