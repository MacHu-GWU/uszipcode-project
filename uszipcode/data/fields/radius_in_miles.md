# radius_in_miles

Column: `radius_in_miles`, derived from the four `bounds_*`.

| Part | Code | Command |
|---|---|---|
| 1. Definition | [`radius_in_miles.py`](radius_in_miles.py) | `mise run pipeline-check` |
| 2. Crawler | none: `build` computes it from the [`bounds_*`](bounds.md) | `mise run pipeline-build` |
| 3. Updates | with the boxes: `TIGER_YEAR` in [`zcta_geometry.py`](../crawlers/zcta_geometry.py) | `mise run pipeline-updates -- radius_in_miles` |
| 4. Verification | [`references/radius_in_miles.py`](../references/radius_in_miles.py) | `mise run pipeline-verify -- radius_in_miles` |

## 1. Definition

Half the diagonal of the box of the ZCTA, in miles: half the distance along the great circle between its south-west and its
north-east corner. The circle with this radius around the middle of the box reaches the corners, so it holds the whole ZCTA.

- **NULL**: the ZIP has no ZCTA, so it has no box.
- **It is the radius of the box, not of the land.** A ZCTA with far-apart parts has a large one: 99503 in Anchorage has 20.7 square
  miles and the largest radius, 141 miles, because its box reaches 8.4 degrees to the west.
- **Half of the ZCTAs have at most 6.1 miles**, and 99 of 100 at most 29.5. The smallest is 0.03 miles (38503, with 0.0014 square
  miles).
- **It is not the 2.x column.** 2.x did not document its radius and stored whole miles; the README compares the two.

The validator allows 0 to 200 miles. It names no number of values: a derived Field has as many as the PK set of a build. In
kilometers the largest radius would be 227, and in meters or feet nearly every radius is above 200.

## 2. Crawler

There is none. `build` computes the radius after the join, from the four `bounds_*` of the same ZIP (`half_diagonal_miles` in
[`core.py`](../core.py)), and stops with rule B4 if a radius is outside the validator.

- The Earth is taken as a sphere with a radius of 6,371.0088 km.
- The box is around the full boundary, water included, and so is the circle.
- Only a build of all ZIPs has the largest radii. A radius in kilometers passes a build of the demo set, which has small ones.

## 3. Updates

It has no source of its own. It changes when a box changes: with each edition of TIGER/Line, see [`bounds.md`](bounds.md). After
`TIGER_YEAR` moved on, build again: the build says for how many ZIPs the radius changed. The second source follows by itself, it
is the Gazetteer of that year.

## 4. Verification

No source has this radius. But the circle holds the whole ZCTA, so it is at least as large as the ZCTA: the radius is at least
that of a circle with the land and water area of the ZCTA, and the Gazetteer has these areas. This must hold for 100% of the
ZCTAs. `verify` computes the radius as `build` does, from the output of the crawler of the boxes.

The closest radius is 25% above its limit (99789 in Alaska, which fills its box). So a radius that is up to 20% too small passes.

- **A fifth pass, or fewer**: the radius is half of what it must be (19.83%), or it is not in miles (in degrees: one of 33,791).
- **About four of five pass**: the radii are those of other ZCTAs (one row off: 78.12%), or of one side of the box only (81.17%).
- **What it does not find**: a radius that is too large. Far too large is for the validator: twice the radius stops a build of all
  ZIPs at 7 of them, and a radius in kilometers at 2. Nor does it find the radii of the edition before: all of 2025 pass with the
  areas of 2026.

| Edition | Radii changed by it | At least the radius of the circle |
|---|---|---|
| 2025 | | 33,791 of 33,791 |
| 2026 | 338, by at most 0.16 miles | 33,791 of 33,791 |
