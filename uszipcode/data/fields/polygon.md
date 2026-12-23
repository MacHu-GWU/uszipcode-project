# polygon

Column: `polygon`.

| Part | Code | Command |
|---|---|---|
| 1. Definition | [`polygon.py`](polygon.py) | `mise run pipeline-check` |
| 2. Crawler | [`zcta_geometry.py`](../crawlers/zcta_geometry.py) | `mise run crawler-zcta-geometry` |
| 3. Updates | `CB_URL` in the crawler | `mise run pipeline-updates -- polygon` |
| 4. Verification | [`references/polygon.py`](../references/polygon.py) | `mise run pipeline-verify -- polygon` |

## 1. Definition

The boundary of the ZCTA as GeoJSON text (RFC 7946): a `Polygon` or a `MultiPolygon`, every point as `[longitude, latitude]` with
six decimals, outer rings counter-clockwise and holes clockwise. The database stores the text compressed; the README shows how to
read it.

- **NULL**: the ZIP has no ZCTA. All 33,791 ZCTAs have a polygon.
- **It is drawn for a map.** The Census Bureau generalized the boundary for the scale 1:500,000; nothing is simplified here. A
  polygon has 4 to 7,453 points (half of them at most 128) and 126 to 177,237 characters. All of them together are 138 MB of text.
- **It can have parts and holes.** 1,652 are a `MultiPolygon` (up to 35 parts), and 1,903 have holes (2,193 holes in all).
- **It ends at the shore, and it is of 2020.** The `bounds_*` are around the full boundary of the year in use, water included: see
  [`bounds.md`](bounds.md).
- **`lat` and `lng` are not always inside.** The internal point of the Gazetteer of 2026 lies outside its polygon for 48 ZCTAs, 38 of
  them on a coast (more than a tenth of the ZCTA is water).
- **A very small ZCTA is rough.** 10173 in Manhattan has 0.0047 square miles and a polygon of 0.0099.

The validator expects at least 33,000 values. A text has no limits to check: what is in it is tested where it is written
(`to_geojson` in the crawler), and its area is compared with a second source.

## 2. Crawler

`zcta-geometry` downloads the cartographic boundary file of the 2020 ZCTAs (67 MB, no key), a shapefile, and writes every record
as GeoJSON text. The other file of the crawler is for the `bounds_*`.

- A shapefile is several files in one zip. The code of the ZCTA (`ZCTA5CE20`) is in the `.dbf` file and the shape in the `.shp` file;
  only the order of the records connects them. The crawler has its own small reader for both, so nothing has to be installed.
- A shapefile has its outer rings clockwise and its holes counter-clockwise; GeoJSON wants the opposite. Every ring is reversed.
- A shapefile does not say which outer ring a hole belongs to. `to_geojson` gives it to the smallest outer ring around it.
- The name of the column ends with `20`, for the ZCTAs of the 2020 census. Those of 2030 will have another name: the crawler stops
  and names the columns it found.

## 3. Updates

The file has one edition, that of 2020; the server has had it since 19 May 2023. The folders of the later years (`GENZ2021` to
`GENZ2026`) have no ZCTA file: asked on 2026-12-22. So nothing is to do for `polygon` when `TIGER_YEAR` moves on, and
`pipeline-updates` only says whether the server still has the same file (`same`).

- **`CHANGED`**: the Census Bureau replaced the file. Run `mise run crawler-zcta-geometry -- --refresh`, read what the crawler says has
  changed, and verify.
- **A file of a later year, or of the ZCTAs of 2030**: put its URL and name into `CB_URL` and `CB_FILENAME`, and the name of the
  column into `KEY_COLUMN`. Set `YEAR` in `references/polygon.py` to a Gazetteer with the same ZCTAs, and choose the two numbers of
  the Reference again from what `pipeline-verify` shows. Write a new row into the table below.

## 4. Verification

No source has the boundary a second time, so a measure of it is compared: its area. `area_in_sqmi` counts the square miles that
the polygon covers on the ellipsoid, without its holes. The Gazetteer has the land and the water area of every ZCTA: that of 2021,
the first with the ZCTAs of 2020 (that of 2020 still has those of 2010). At least 90% of the areas must be within 1%.

The measure was counted apart from the pipeline, on the full boundaries of TIGER/Line 2026 (51 million points): their area is the
land and water area of the Gazetteer of 2026 within 0.03%, for all 33,791 ZCTAs. So the 3,067 polygons that differ by more than 1%
do so because of how they are drawn:

- 1,526 lie between the land area and land plus water: the polygon ends at the shore, and the Gazetteer counts the sea of the ZCTA;
- 1,196 are of a ZCTA below one square mile, where the line of a map at 1:500,000 changes the area by more;
- 345 are larger: 256 below the land area (129 of them by less than 1%) and 89 above land plus water.

What a failed comparison looks like:

- **Next to none agree**: the polygons are those of other ZCTAs (one row off: 0.68%), or longitude and latitude are the wrong way
  round (0.04%).
- **A few points below 90%**: holes or parts are handled wrongly. A hole counted as land: 88.56%. The holes left out: 89.39%. Only
  the first part of every `MultiPolygon`: 87.15%.
- **Many differ a little**: the coordinates lost decimals (three decimals: 83.36%; two: 30.18%).
- **What it does not find**: a polygon in the wrong place with the same area, mirrored or moved to the east (moved one degree to the
  north it has another area: 7.18%). A few wrong or missing polygons: without 100 of them 90.79% agree, and the validator allows
  791 to be missing. The full boundary in place of the generalized one: its area agrees even better.

| Boundary file | Gazetteer | Areas within 1% |
|---|---|---|
| 2020 | 2021 | 30,724 of 33,791 (90.92%) |
