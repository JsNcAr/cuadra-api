# Requirements: pipeline and API

Status: accepted, 2026-12-27; updated since. Numbers marked (p) are proposals
still to confirm. Progress is in [ROADMAP.md](ROADMAP.md).

Priority: `Must` is needed for v0.1, `Should` is wanted for v0.1 but can slip,
`Could` is later. Identifiers are never reused.

## Collection

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-01 | Collect apartment sale and rent listings in urban Bogota from Fincaraiz | Must | A crawl stores records for both operations |
| FR-02 | Collect the same from Metrocuadrado | Must | Same |
| FR-03 | Run each source weekly without a person starting it. Built last in v0.1; until then crawls are started by hand | Must | A scheduled run of each source completes unattended |
| FR-04 | Save every response before parsing it | Must | A stored week can be re-parsed with no network access |
| FR-05 | Record each run: source, start, end, status, counts | Must | Every run has one record, failed ones included |
| FR-06 | Add a source without changing other sources' code | Should | A new spider and parser are enough |

## Processing

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-10 | Validate every record against one schema; quarantine failures with a reason | Must | An invalid fixture ends up in quarantine |
| FR-11 | Store one value per field, with a fixed type and unit | Must | Schema tests reject lists and text in numeric fields |
| FR-12 | Keep a price observation per listing and crawl | Must | A changed price appears as two observations |
| FR-13 | Mark a listing inactive after 2 successful full crawls without it (p) | Must | A failed crawl marks nothing inactive |
| FR-14 | Group listings that are the same property, within and across sources | Should | Precision of at least 95% on a hand-labelled sample (p) |
| FR-15 | Assign localidad, barrio and estrato from official layers | Must | Known coordinates give known zones |
| FR-16 | Compute distance to the nearest TransMilenio station | Should | Known points give known distances |
| FR-17 | Flag listings that break the quality rules and leave them out of aggregates | Should | A fixture outlier is flagged and does not change its zone figure |
| FR-18 | Compute distance to the nearest park and mall | Should | Known points give known distances |

## Releases

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-20 | Build an immutable monthly release with listings, price history, aggregates, zones and metadata | Must | Rebuilding a name that exists fails |
| FR-21 | Publish only allow-listed fields | Must | A new database column does not appear in a release |
| FR-22 | Never publish publisher or agent details, descriptions or photos | Must | A test scans release files for these fields |
| FR-23 | Bulk listing files carry the same fields and values as the API, including address, portal URL and exact coordinates | Must | A listing is identical in the file and in the API response |
| FR-24 | Block a release that fails the quality thresholds until a person overrides it | Must | A fixture with 30% fewer listings is blocked |
| FR-25 | Exclude suppressed listings from the API and every release, and replace published files that contain them with a `-rN` release | Must | A suppressed ID is in no file the server serves |
| FR-26 | Leave aggregates with fewer than 5 properties blank (fewer than 5 listings until FR-14 exists) | Should | A small zone has null figures and a status |
| FR-27 | Publish the April 2025 listings as a historical category, apart from collected data: its own file, a filter in the API, excluded by default and from current aggregates and series | Could | Default results and aggregates are unchanged after the import |
| FR-28 | Include in each release GeoJSON of barrios and localidades with median price per m2, listing count and status, for sale and for rent | Must | The file draws a price map without joining other files |
| FR-29 | Include in each release the listings as GeoJSON points | Could | Point count equals listings with coordinates |

## API

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-30 | List listings, filtered by operation, localidad, barrio, price, area, rooms, stratum and active | Must | One test per filter |
| FR-31 | Page listing results with a cursor and a maximum page size of 100 (p) | Must | Paging visits each result once |
| FR-32 | Return one listing with price history, address, portal URL and exact coordinates | Must | Contract test |
| FR-33 | Return zones as GeoJSON with their aggregates, for sale and for rent | Must | Valid GeoJSON; figures equal FR-34 |
| FR-34 | Return market aggregates by zone, operation and stratum | Must | Figures equal the release files |
| FR-35 | Return aggregates over time | Should | One point per release |
| FR-36 | List releases and their files with checksums | Should | Checksums match the files |
| FR-37 | Name the release in every data response | Must | Contract test |
| FR-38 | Serve OpenAPI documentation in production | Must | `/api/v1/docs` answers |

## API for the website

Added 2026-12-29 from the website's needs. FR-47 and FR-51 to FR-53 are built.
The website filters in the
browser over FR-51, so most query features below dropped to `Could`: they remain
useful to other API users.

| ID | Requirement | Priority | Check |
|---|---|---|---|
| FR-39 | Filter and sort rentals by monthly cost, rent plus admin fee. A listing that states no admin fee is marked as such | Could | A budget excludes a listing whose rent fits and total does not |
| FR-40 | Filter by minimum bedrooms, bathrooms and parking spaces | Could | One test per filter |
| FR-41 | Filter by several barrios or localidades at once | Could | Results are the union |
| FR-42 | Filter by maximum distance to a TransMilenio station | Could | Known points give known results |
| FR-43 | Filter by amenities, such as lift, parking or pets allowed | Could | Only listings with all chosen amenities return |
| FR-44 | Sort by price, price per m2, area or first seen, with cursor paging | Could | Paging visits each result once in every order |
| FR-45 | Return how many listings match the filters | Could | The count equals the results over all pages |
| FR-46 | Show a property once, with its other adverts listed | Could | Two matched adverts give one result |
| FR-47 | Find a listing by its portal link or portal code | Must | A pasted link returns the listing |
| FR-48 | Return listings similar to a given one | Could | Results share operation, barrio and stratum, with similar area |
| FR-49 | Filter by a map area (bounding box) | Could | Only points inside return |
| FR-50 | List barrios and localidades with names and codes, without boundaries | Could | A search box can be filled from it |
| FR-51 | Include in each release a compact map file for rent and one for sale: per advert its property group, coordinates, price, admin fee, area, bedrooms, bathrooms, parking, stratum, barrio and localidad, station distance, amenities, first seen, active, and whether it is flagged; with the names of the zones ([MAP_FILE.md](MAP_FILE.md)) | Must | Every advert in the release appears once per operation it has; figures computed from it equal the market files; at most 1.5 MB compressed |
| FR-52 | Include in each release the advert identifiers and portal links, in small files that follow the map file's row order | Must | Every row of a map file has its identifier and link; suppressed adverts are absent |
| FR-53 | Publish a small file naming the current release, readable without the API | Must | After a release it names that release |

Publisher contacts and photos stay unpublished (FR-22): the website sends people
to the portal's advert for both.

## Non-functional

| ID | Requirement | Priority | Check |
|---|---|---|---|
| NFR-01 | Freshness: a release is published within 10 days of month end (p) | Should | Release dates |
| NFR-02 | Speed: 95% of API requests answer within 500 ms with 100,000 listings (p) | Should | Load test |
| NFR-03 | Rate limit of 60 requests a minute per client IP, with a 429 and `Retry-After` | Must | Test behind the proxy |
| NFR-04 | Importing a release causes no downtime and no partial data | Must | Requests during an import succeed |
| NFR-05 | The server holds no publisher details and no raw responses | Must | The import schema has no such fields |
| NFR-06 | The home database and raw archive are backed up to another machine weekly (p) | Must | A restore is tested once |
| NFR-07 | A failed crawl or blocked release notifies the maintainer within a day | Should | Forced failure sends a notice |
| NFR-08 | Crawl at most 1 request a second per source (p) | Must | Crawler settings and logs |
| NFR-09 | Lint, type check and tests pass in CI before merge | Must | Branch protection |
| NFR-10 | A removal request is handled within 7 days (p) | Must | Contact address published; procedure written |
| NFR-11 | Anyone can run it on their own machines: no account, folder, disk, port or host name is assumed; each comes from a settings file or the environment | Must | Deployment files render from another operator's settings |

## Decisions on open questions

| Date | Decision |
|---|---|
| 2026-12-27 | The April 2025 listings are published as a separate historical category (FR-27) |
| 2026-12-27 | Property matching (FR-14) is a `Should` |
| 2026-12-27 | The API limit of 60 requests a minute stands (NFR-03) |
| 2026-12-27 | Licence: MIT for the code, CC BY-NC-SA 4.0 for the data |
| 2026-12-27 | Bulk files carry the full listing data, the same as the API (FR-23) |
| 2026-12-27 | The minimum sample rule (FR-26) is a `Should` |
| 2026-12-27 | Price map data is published as GeoJSON (FR-28) |
| 2026-12-27 | Releases carry price changes only, not every weekly observation |
| 2026-12-27 | Barrios are the catastral sectors |
| 2026-12-27 | All parks in the city layer count |
| 2026-12-27 | Malls: the Builker list for now, to be expanded later |
| 2026-12-27 | Outliers are flagged and left out of aggregates (FR-17) |
| 2026-12-27 | Park and mall distances are part of v0.1 (FR-18) |
| 2026-12-27 | An impossible admin fee is blanked; it does not reject the listing |
| 2026-12-29 | The website is for people looking for a home and for portfolio visitors; rent first, sale too |
| 2026-12-29 | Releases stay monthly for now; more frequent updates may come later |
| 2026-12-29 | The website filters in the browser over a release map file (FR-51), not through the API |
| 2026-12-29 | Hosting: the maintainer's home server first, and anyone's through settings (NFR-11) |
| 2026-12-29 | FR-26 leaves figures blank below 10 properties instead of 30; the website marks 10 to 29 as approximate |
| 2026-12-30 | FR-26 lowered to 5 properties; the website marks 5 to 14 as approximate |

## Open questions

1. How are failures notified (NFR-07)? Decide later; probably a Telegram bot.
