# land_area_in_sqmi

Column: `land_area_in_sqmi`. `population_density` is derived from it.

| Part | Code | Command |
|---|---|---|
| 1. Definition | [`land_area_in_sqmi.py`](land_area_in_sqmi.py) | `mise run pipeline-check` |
| 2. Crawler | [`zip_basics.py`](../crawlers/zip_basics.py) | `mise run crawler-zip-basics` |
| 3. Updates | `GAZETTEER_YEAR` in the crawler | `mise run pipeline-updates -- land_area_in_sqmi` |
| 4. Verification | [`references/land_area_in_sqmi.py`](../references/land_area_in_sqmi.py) | `mise run pipeline-verify -- land_area_in_sqmi` |

## 1. Definition

The land area of the ZCTA in square miles, without its water (that is `water_area_in_sqmi`). A decimal number with three
decimals, as the Census writes it.

- **NULL**: the ZIP has no ZCTA (58% of the PO box ZIPs have none). All 33,791 ZCTAs have a value, from 0.001 to about 13,680 (99557 in Alaska).
- **Very small areas are rough**: about 90 ZCTAs have 0.01 square miles or less. With three decimals their `population_density` can be
  off by a large part.

The validator allows 0 to 20,000 and expects at least 33,000 values. The upper limit lies above the largest ZCTA but below its area
in km2, acres or square meters, so a file in another unit stops the crawler.

## 2. Crawler

The Census Gazetteer has one small file with all ZCTAs (1 MB, no key). `zip-basics` reads it together with five other files,
because `lat`, `lng` and `timezone` need it too. The column is `ALAND_SQMI`.

- The file changes its form between years: the cells are separated by tabs or by `|`, and some have spaces around them. The parser
  looks at the header line and strips every cell.
- `ALAND` is the same area in square meters. Reading it by mistake stops the crawler (D8).
- The crawler also needs the HUD token (see [Run](../README.md#run)), but not for this column. With the files in the
  cache no key is read.

## 3. Updates

One new edition per year; the last three appeared between 30 August and 10 September. Each has its own URL, so
`pipeline-updates` reports it as `NEW`; the file in use never changes.

Set `GAZETTEER_YEAR` in `zip_basics.py` to the new year. It moves the ZCTA file and the counties file together. TIGER/Line
(`bounds_*`) need not be updated at the same time: every point of the 2026 Gazetteer lies inside its box of 2025.

The set of ZCTAs stays the same until those of the 2030 census. Expect no new or gone rows, and changed values where the Census
corrected water and land, in `land_area_in_sqmi`, `water_area_in_sqmi`, `lat` and `lng`. How many is in the table below.

## 4. Verification

The second source is a table of the 2020 census that relates ZCTAs to counties and gives the land area of each ZCTA in square
meters. The areas are those of 2020, so they need not be equal: 98% must be within 1%.

- **The largest differences are real corrections** at coasts and rivers, such as 92155 on the coast of San Diego: 0.393 in 2020,
  0.561 in the 2025 edition and 0.551 in that of 2026.
- **Few or no ZCTAs agree**: another unit, another column, or rows that were mixed up.
- **The share falls a little with every edition**, because the corrections add up. If it comes close to 98%, look at the
  differences before lowering the limit.

| Edition | Values changed by it | Within 1% of the second source |
|---|---|---|
| 2025 | | 33,606 of 33,791 (99.45%) |
| 2026 | 2,028 land areas (34 by more than 1%), 793 water areas, 7,485 `lat`, 7,550 `lng` | 33,572 of 33,791 (99.35%) |
