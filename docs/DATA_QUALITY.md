# Data quality

Status: accepted, 2026-12-27.

## Three tiers

| Tier | Question | Effect |
|---|---|---|
| 1. Hard limits | Is the value possible? | quarantined, not loaded; admin fee and private area are blanked instead |
| 2. Cross-field rules | Do the values agree with each other? | loaded and flagged |
| 3. Statistical outliers | Is it far from similar listings? | loaded and flagged |

A flagged listing stays visible, with its flags, and is left out of aggregates.
Unusual homes exist, so only the impossible is rejected.

Tier 1 limits are in [config/quarantine.toml](../config/quarantine.toml), and the
rules of tiers 2 and 3 in [config/outliers.toml](../config/outliers.toml).

## Tier 2: cross-field rules

| Flag | Rule | April offers caught |
|---|---|---|
| `price_m2_range` | sale under 1 million or over 30 million per m² | 13 |
| `price_m2_range` | rent under 8,000 or over 200,000 per m² | 9 |
| `area_per_bedroom` | less than 10 m² per bedroom | 5 |
| `admin_fee_over_rent` | admin fee higher than the rent | 8 |

## Tier 3: statistical outliers

Flag: `price_m2_outlier`.

1. Take `ln(price / area)`, separately for sale and rent.
2. Compare with the median of the same barrio and stratum. With fewer than 30
   offers, use localidad and stratum, then the stratum across the city.
3. Score with the modified z-score, `0.6745 × (value − median) / MAD`, where MAD
   is the median absolute deviation for that comparison level.
4. Flag when the score is beyond ±3.5 (Iglewicz and Hoaglin).

The median and MAD are used because the errors being searched for would distort
a mean and standard deviation.

## Result on April 2025

Run on the 19,088 offers inside the hard limits, with barrios from the catastral
sector layer and official estrato.

| | Offers | Flagged | Too high | Too low |
|---|---|---|---|---|
| sale | 9,633 | 96 | 75 | 21 |
| rent | 9,455 | 50 | 25 | 25 |

The most extreme cases look like entry errors: 120 m² at 9,450 million, or
587 m² at 233 million, about 8% of the local price per m².

Filtering matters much more for means than for medians. Across localidades,
including the bad values moved the mean price per m² by up to 1,192% and the
median by up to 8%. **Publish medians and quartiles, not means.**

These numbers were not checked against the original adverts, so the share of
false positives is unknown. Label about 100 flagged and 100 unflagged listings
before trusting the threshold.

## Property matching (FR-14)

Two listings are the same home when they are used homes within 60 m with the
same rooms and stratum, areas within 1 m², asking prices within 3%, and floor,
parking and admin fee agreeing where both are known. Every pair in a group must
satisfy this. New, off-plan and under-one-year homes are never matched, because
projects sell identical units. For the same reason two adverts on one portal are
matched only if one reposts the other: same price, and the same floor or text.
The rule is in `pipeline/quality/matching.py`.

Precision is unmeasured until `matches.csv` is labelled; the target is 95%.

## Also worth checking

- The same advert posted several times inflates sample sizes (property matching,
  FR-14).
- A price change of more than 40% between weeks.
- A point outside its stated barrio by a long way.
- The share flagged per crawl and source. A jump means a parser broke, and
  should block the release (FR-24).

## Later

A price model (for example LightGBM) whose large residuals are flagged would
account for bathrooms, parking and age. It needs clean data first, so it follows
the tiers above.

## Storage

Flags are kept in `core.listing_flag` with the score and the rules version, and
published as `quality_flags`: `rule` for a whole listing, `sale:rule` or
`rent:rule` for one offer. They are recomputed for each release.
