# Data sources

Checked 2026-12-27 with a few requests from one machine, using the user agent
`cuadra-probe/0.1`. The probe script is throwaway code and is not in the
repository.
The samples are small (63 Fincaraiz records, one Metrocuadrado detail page), so
read fill rates as indications.

## Summary

| | Fincaraiz | Metrocuadrado |
|---|---|---|
| Public pages answered | yes | yes |
| Where the data is | `__NEXT_DATA__` JSON in search pages | `self.__next_f` chunks in search and detail pages |
| Requests for one full crawl | about 1,375 search pages | about 800 API requests (estimate) |
| Coordinates | search page | search API |
| Listings, sale / rent | 21,500 / 7,354 | 28,892 / 9,641 |
| Ready for v0.1 | yes | yes, with the website's API key |

## Fincaraiz

**Result limit (found by the first full crawl, 2026-12-27).** A query reports
its full total and page count, but serves only about 10,000 distinct listings:
from page 477 of 1,024 it repeats earlier ones. That crawl saw 9,995 of 21,500
sales and 7,346 of 7,354 rentals. Sales are therefore split with
`?&stratum[]=N` (0 to 6, and 110), none of which exceeds the limit (largest:
stratum 6, 7,255). Those values added up to 21,411, so about 0.4% of sales have
none and can be missed.

With the split, a full crawl on 2026-12-27 saw 21,342 of 21,500 sales (99.3%)
and 7,354 of 7,354 rentals, in 1,375 requests and 27 minutes.

### Access

- `/venta/apartamentos/bogota/bogota-dc`, then `/pagina2` and so on.
- `/arriendo/apartamentos/bogota/bogota-dc` for rent.
- 21 listings a page. The last page of each operation returned records, so the
  whole result set appears reachable. At 1 request a second this is about 25
  minutes. Detail pages are not needed for the fields below.
- Path: `props.pageProps.fetchResult.searchFast` (`data`, `paginatorInfo`).

### Fields

| Cuadra field | Source field | Notes |
|---|---|---|
| external ID, URL | `id`, `link` | |
| price | `price.amount` | COP in every sample seen; check `price.currency` |
| admin fee | `commonExpenses.amount` | |
| area | `m2Built`, `m2apto` | `m2apto` is sometimes missing or zero |
| rooms | `bedrooms` | not `rooms`, which was 0 where `bedrooms` was 2 |
| bathrooms, parking, floor | `bathrooms`, `garage`, `floor` | 0 may mean unknown |
| stratum | `stratum` | 0 means unknown |
| age | `technicalSheet.constructionYear` | a band such as "9 a 15 anos"; `antiquity` is its code; `construction_year` was always empty |
| condition | `technicalSheet.construction_state_name` | |
| amenities | `facilities[].name` | map to the fixed list |
| address | `address`, `showAddress` | often a nearby landmark and street, not a door number |
| point | `latitude`, `longitude` | accuracy unknown |
| dates | `created_at`, `updated_at` | the portal's own dates |

Never publish `owner`, `seller`, `description` or images (see "What is loaded").

### Rules

- robots.txt for all agents disallows, among others, paths matching
  `/venta/*-y-*` and `/arriendo/*-y-*`. The paths above do not match.
- **Terms of use:** reviewed by the maintainer (2026-12-27): use is acceptable
  as long as the data stays completely free.

## What is loaded

The database keeps title, description, publisher company and image URLs in the
`private` schema, which is never published. Phone numbers, WhatsApp texts,
private sellers' names, visitor names, property registry numbers and apartment
numbers are not loaded; they exist only in the raw archive.

## Metrocuadrado

A full split crawl on 2026-12-27 saw 28,888 of 28,891 sales and 9,629 of 9,638
rentals, in 778 requests and 13 minutes.

### Access

- `/apartamentos/venta/bogota/` embeds 65 listings and a total of 28,893.
- `?page=2` and `?from=65` returned the same listings, so public pages do not
  paginate that way.
- Barrio pages such as `/apartamentos/venta/bogota/cedritos/` return other
  listings, but only one page of each. That cannot give full coverage.
- The search API (`/rest-search/search`) answers 401 without an API key. With
  the key the website uses, as in the earlier fork, it answers 200. Keep the key
  in `METROCUADRADO_API_KEY`, never in the repository.
- Parameters: `realEstateTypeList`, `realEstateBusinessList`, `city`, `from`,
  `size`. A first page asked for 50 returned 65, so de-duplicate by ID.
- Result order is not stable: one run repeated 3 listings between two pages,
  another none. A crawl may miss some listings, which matters for FR-13.
- One query reaches about 10,000 listings: `from=10000` returned results,
  `from=20000` none. Sales exceed that, rent does not.
- **Split sales to get past the limit.** `roomList=0..5` added up to 28,901
  against a total of 28,892. Only 3 rooms (15,049) exceeded the limit, and
  `roomList=3&bathroomList=0..5` added up to 15,048, the largest part being 4,593.
- `zone` and `neighborhood` also filter, but many listings have no zone, so zones
  alone miss some. `stratum` and price parameters tried had no effect.

### Fields in search results

No detail pages are needed.

| Cuadra field | Source field | Notes |
|---|---|---|
| external ID, URL | `midinmueble`, `link` | |
| price | `mvalorventa`, `mvalorarriendo` | 0 or null when not offered |
| admin fee | `data.mvaloradministracion` | not always present |
| area | `marea`, `areaprivada` | `areaprivada` is rarely filled |
| rooms, bathrooms, parking | `mnrocuartos`, `mnrobanos`, `mnrogarajes` | text |
| stratum | `estrato` | |
| condition | `mestadoinmueble` | new or used |
| barrio, zone | `mbarrio`, `mzona` | use our own polygons instead |
| point | `localizacion` | `ubicacionaproximada` marks approximate ones |
| amenities and more | `featured` | `name:value` strings |

Contact fields (`contactPhone`, `whatsapp`, `whatsappMessage`,
`data.mnombrevisitor`) are never loaded. `comment` and images are loaded as
private data only (see "What is loaded").

### Detail pages

A detail page (`/inmueble/...`) had `propertyId`, `salePrice`, `rentPrice`,
`area`, `areac`, `rooms`, `bathrooms`, `garages`, `stratum`, `builtTime`,
`propertyState`, `coordinates`, `neighborhood`, `commonNeighborhood` and
`featured` (amenities). Counts arrive as text. New-build projects
(`/proyecto/...`) are mixed into results and need a flag or a filter.

`geopoints` in search results are nearby places, not the listing's position.

### Rules

- robots.txt disallows `/detail/`, not `/inmueble/`.
- Terms of use (undated, read 2026-12-27 from
  `/metrocuadrado-header/terminoscondiciones/`): no clause found on scraping or
  an API. They forbid using software to interfere with the platform and trying
  to get around security filters, and allow sharing material only without
  economic gain.

## Effect on the design

1. **Start with Fincaraiz**, then add Metrocuadrado. Both give sale and rent with
   coordinates from search results, with no browser.
2. **Scrapy without Selenium** is enough for both.
3. **Unknown is not zero.** Parsers turn 0 into null for stratum, floor, area and
   age. Whether 0 parking means none or unknown needs checking.

## Open questions

1. Metrocuadrado's key was not issued to this project and can change without
   notice. Using it carries more risk than reading public pages.
2. Some Fincaraiz listings set `showAddress` to false and still carry an address.
   Recommended: do not publish the address for those.
