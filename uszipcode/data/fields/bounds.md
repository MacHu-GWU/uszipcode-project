# bounds

Columns: `bounds_west`, `bounds_east`, `bounds_north`, `bounds_south`. [`radius_in_miles`](radius_in_miles.md) is derived from them.

| Part | Code | Command |
|---|---|---|
| 1. Definition | [`bounds.py`](bounds.py) | `mise run pipeline-check` |
| 2. Crawler | [`zcta_geometry.py`](../crawlers/zcta_geometry.py) | `mise run crawler-zcta-geometry` |
| 3. Updates | `TIGER_YEAR` in the crawler | `mise run pipeline-updates -- bounds_west` |
| 4. Verification | [`references/bounds.py`](../references/bounds.py) | `mise run pipeline-verify -- bounds_west` |

## 1. Definition

The box around the ZCTA, in degrees: its smallest and largest longitude (west, east) and latitude (south, north). It is the box of
the full boundary, water included.

- **NULL**: the ZIP has no ZCTA. All 33,791 ZCTAs have the four values.
- **West is less than east**: no ZCTA crosses the 180th meridian. One that did would have `bounds_west` > `bounds_east`.
- **A box can be much larger than the place.** A ZCTA with far-apart parts has one box around all of them: that of 99503 in Anchorage
  is 8.4 degrees wide.
- **It is not the box of [`polygon`](polygon.md).** That column ends at the shore and is of 2020. For 350 ZCTAs the box reaches
  more than a mile beyond it (18 miles for 93940 in Monterey), and for 26 the polygon reaches more than 0.1 mile beyond the box
  of 2026.

The validators allow -180 to 180 for a longitude and -15 to 72 for a latitude, and expect at least 33,000 values of each. The ZCTAs
lie between American Samoa (14.4 degrees south) and the north coast of Alaska (71.3 north), and none lies between 64.5 degrees west
and 144.6 east. So a longitude in a latitude column stops the crawler, and so do coordinates in meters.

## 2. Crawler

`zcta-geometry` downloads the TIGER/Line ZCTA shapefile (529 MB, no key) and reads one thing from it: the box that every record
carries (`Xmin`, `Ymin`, `Xmax`, `Ymax`). The second file of the crawler is for `polygon`.

- The download takes 10 to 20 minutes, and the connection can break. The crawler continues where it stopped, so it can make more
  requests than it downloads files.
- A shapefile is several files in one zip. The code of the ZCTA (`ZCTA5CE20`) is in the `.dbf` file and the box in the `.shp` file;
  only the order of the records connects them. The crawler has its own small reader for both, so nothing has to be installed.
- The name of the column ends with `20`, for the ZCTAs of the 2020 census. Those of 2030 will have another name: the crawler stops
  and names the columns it found.
- The box that a record carries is the box of its points: counted apart from the crawler for all 33,791 records of the 2025 and
  the 2026 file.

## 3. Updates

One new edition per year: 23 September 2025 and 7 October 2026, two to four weeks after the Gazetteer of the same year. Each has its
own URL, so `pipeline-updates` reports it as `NEW`; the file in use never changes.

Set `TIGER_YEAR` in `zcta_geometry.py` to the new year. The second source follows by itself: it is the Gazetteer of that year. The
Gazetteer in use for `lat` and `lng` (`GAZETTEER_YEAR` in `zip_basics.py`) is another constant and can move on its own.

The set of ZCTAs stays the same until those of the 2030 census. Expect no new or gone rows, and a few hundred boxes that moved
a little where the Census corrected a boundary. How many is in the table below. `radius_in_miles` changes with each of these boxes.
`polygon` does not change: its file has one edition only, that of 2020.

## 4. Verification

The second source is the Gazetteer ZCTA file (1 MB): the internal point of every ZCTA, which the Census Bureau puts inside the ZCTA.
A point is not a box, so the values are not compared for being equal. Every point must lie in its box: the west and the south edge
are at most the longitude and the latitude of the point, the east and the north edge at least. This must hold for 100% of the ZCTAs,
on each edge.

- **About half of the ZCTAs fail on every edge**: the boxes are those of other ZCTAs, the rows were mixed up. With the real boxes one
  row off, 54% to 60% pass on each edge.
- **Two edges fail for nearly all ZCTAs, the other two for none**: west and east, or north and south, are the wrong way round.
- **One ZCTA fails**: look at that record of the file. A box of another ZCTA close by would do this.
- **What it does not find**: a box that is too large still holds its point. So do the boxes of the edition before: all boxes of 2025
  hold the points of 2026. That the file is the one of `TIGER_YEAR` is a check of `crawl` and `build` (rules C9 and B2).

| Edition | Values changed by it | Points in their box |
|---|---|---|
| 2025 | | 33,791 of 33,791 |
| 2026 | 415 values in 338 ZCTAs (115 south, 106 west, 104 north, 90 east), 401 of them by at most 0.001 degrees, the largest by 0.015 (the east edge of 99827) | 33,791 of 33,791 |
