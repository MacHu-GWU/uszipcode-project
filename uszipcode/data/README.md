# uszipcode 3.0 data pipeline: the crawler registry

Builds the 3.0 database from the outputs of named crawlers. Rows are PKs (ZIP codes), columns are
`zipcode` plus one column per Field, and NULL simply means "no value" (a PO box ZIP has no population).

This package, `uszipcode/data/`, holds all the crawler and data-cleaning code. It is on its own: it imports
nothing from the rest of `uszipcode`, and the rest of `uszipcode` imports nothing from it. Its tests are in
[`tests/data/`](../../tests/data). What it downloads and writes goes to
[`data_pipeline/`](../../data_pipeline/README.md) at the repository root, so none of that is installed
with the package.

## Layout

The functionality, the crawlers and the Fields are kept apart, so that new columns only add small
files and never touch the functionality. [`test_db_structure.py`](../../tests/data/test_db_structure.py) fails
if a module crosses these lines.

| Where | What | Rule |
|---|---|---|
| `uszipcode/data/*.py` | **the functionality**: [`core`](core.py), [`checks`](checks.py), [`fetch`](fetch.py), [`files`](files.py), [`updates`](updates.py), [`crawl`](crawl.py), [`verify`](verify.py), [`build`](build.py), [`documents`](documents.py), [`cli`](cli.py) | knows no data source and no column; only `fetch.py` opens a URL |
| [`crawlers/`](crawlers) | **one module per data source**; [`__init__.py`](crawlers/__init__.py) holds `CRAWLERS`, the registry | downloads and parses; claims Fields by their modules; cannot open a URL and never reads a value |
| [`fields/`](fields) | **one module per Field or per group of Fields**; [`__init__.py`](fields/__init__.py) holds `FIELDS`, the catalog | says what the column is and how to read it from a source row; imports only `core` |
| [`fields/history/`](fields/history) | the same for the history Fields; [`__init__.py`](fields/history/__init__.py) holds `HISTORY_FIELDS` | the same rules |
| [`references/`](references) | **a second official source for a Field**, one module per Field module; [`__init__.py`](references/__init__.py) holds `REFERENCES` | downloads and parses, like a crawler; `pipeline-verify` compares it with the crawler output |
| [`__main__.py`](__main__.py) | joins them | the only place that does |
| [`keys.py`](keys.py), [`zipcodes.py`](zipcodes.py) | the two API keys, each defined once, and the form of a ZIP | what the crawlers and `zipcode_universe` share |
| [`zipcode_universe/`](zipcode_universe/README.md) | builds the list of PKs; its files are downloaded by `fetch.py` too | the functionality does not import it |

| Concept | Rule |
|---|---|
| **PK** | a 5-digit ZIP as text with leading zeros |
| **PK set** | the rows of one build: `demo` (3 ZIPs), `full` (every ZIP of [`zipcode_universe`](zipcode_universe/README.md)) or a CSV file with a `zipcode` column |
| **Field** | one column: name, dtype (`int`/`float`/`str`), description, unit, `extract` and `examples`. The catalog's order is the column order |
| **Validator** | what a correct column of a Field looks like: the lowest and the highest value, and how many rows have one. `crawl` applies it before it writes (rules D8 and D9), so a source that changed its unit, its special codes or its coverage stops the run. Optional: `land_area_in_sqmi` and `median_household_income` have one so far |
| **Source row** | one row of a data source under its own column names, e.g. `{"P1_001N": "32612"}` |
| **Crawler** | a name, the Fields it claims, the files it downloads and a pure `parse()` that yields `(zipcode, source row)`. Every Field is claimed by exactly one crawler |
| **Edition** | a source that puts every year under its own URL: its name, the year in use and the URL with `{year}` in it. `pipeline-updates` asks for the years after the one in use |
| **Reference** | a second official source of a Field, never a file its crawler reads: its download, a `parse()`, how to read the value (or a limit for it), what to measure of a value that no source has (the area of a boundary), and how exact the agreement must be. `pipeline-verify` compares it ZIP by ZIP with the crawler output. `land_area_in_sqmi`, the four `bounds_*`, `radius_in_miles`, `median_household_income` and `polygon` have one so far |
| **Derived Field** | a Field with `inputs`: other Fields earlier in the catalog. No crawler claims it; `build` computes it after the join (e.g. `population_density`) |
| **History Field** | a Field of the second catalog, `HISTORY_FIELDS`, claimed by a history crawler (`history=True`). A history crawler has one row per ZIP and year, and adds a `year` column to its source rows. In the database a history Field `x` is one column, `x_by_year`: the values of the ZIP by year, as JSON |
| **Compressed Field** | a `str` Field with `compressed=True` (the boundary): text in the crawler output, a zlib BLOB in the database |
| **Simple Field** | a Field with `simple=True`: also a column of the simple release, the small database with a part of the columns |

`crawl` runs one crawler: fetch (the only network step, cached), parse (offline), each claimed Field
reads its value from the source rows, check the output contract, write. `build` left-joins every crawler
output onto the PK set, computes the derived Fields, and folds the rows of the history crawlers into one
JSON value per ZIP and history Field. From the same rows it also writes the simple release. It never
downloads anything, so switching PK sets is free.

A Field module is this short ([`fields/population.py`](fields/population.py)):

```python
FIELDS = (
    Field(
        name="population",
        dtype=int,
        description="Total population of the ZCTA, 2020 Census DHC table P1 (P1_001N)",
        unit="people",
        extract=column("P1_001N", parse_int),
        examples=(({"P1_001N": "32612"}, 32612), ({"P1_001N": "0"}, 0), ({"P1_001N": None}, None)),
    ),
)
```

A distribution is one module with one column per bucket; each bucket is the sum of its source columns
([`fields/population_by_age.py`](fields/population_by_age.py)):

```python
FIELDS = field_group("population_by_age", "2020 Census DHC table P12, ZCTA", "people", (
    ("male_0_4", "Male 0-4", ("P12_003N",)),
    ("male_15_19", "Male 15-19", ("P12_006N", "P12_007N")),
    ...
))
```

A crawler claims Fields by their modules, so a typo is an import error
([`crawlers/zcta_geometry.py`](crawlers/zcta_geometry.py)):

```python
fields=field_names(bounds, polygon),
```

## The four parts of a Field

Sources change, and so do the people who look after them. So everything needed to keep a Field up to date is next to its code,
in four parts. What a program can decide is code with a command. What has to be known or judged is in a short note per Field, one
page with the same four sections, and the way through a whole task is a SKILL.

| Part | Code | Command |
|---|---|---|
| 1. Definition: what it means, its type, its validator | `fields/<name>.py` | `mise run pipeline-check` |
| 2. Crawler: how to get it, the pitfalls | `crawlers/<source>.py` | `mise run crawler-<source>` |
| 3. Updates: ask before downloading | the `Edition` in the crawler | `mise run pipeline-updates -- <name>` |
| 4. Verification: compare with a second source | `references/<name>.py` | `mise run pipeline-verify -- <name>` |

Five of the 52 Field modules have all four parts and a note so far (`pipeline-check` counts them):
[`land_area_in_sqmi`](fields/land_area_in_sqmi.md), [`bounds`](fields/bounds.md) with its four columns,
[`radius_in_miles`](fields/radius_in_miles.md), which is derived from them, [`median_household_income`](fields/median_household_income.md)
and [`polygon`](fields/polygon.md), a long text.

| SKILL | For |
|---|---|
| [`update-data`](../../.claude/skills/update-data/SKILL.md) | a new edition of a source, and the check once a quarter |
| [`fix-source`](../../.claude/skills/fix-source/SKILL.md) | a source changed and a command fails |
| [`add-field`](../../.claude/skills/add-field/SKILL.md) | a new column or source, or completing one of the other 47 |

The SKILLs are written for an AI agent (Claude Code finds them by itself in `.claude/skills/`) and read just as well by a person.
`pipeline-check` fails if a note or SKILL links to a file or names a task that does not exist.

## Run

The tasks are in [`mise.toml`](../../mise.toml) at the repository root. It pins Python 3.12; the pipeline
needs 3.11 or newer (it reads `mise.toml` with `tomllib`) and only the standard library, plus `pytest`
for the tests. Once per clone:

```
mise trust
mise install
mise run pipeline-setup
```

| Command | What it does |
|---|---|
| `mise run pipeline-check` | checks the catalog, the claims, the tasks and the documents; prints the catalog |
| `mise run crawler-<name>` | runs one crawler, e.g. `mise run crawler-census-dhc` (cached download), and says what changed in its output: new and gone rows, the number of changed values of each Field, and the largest change of each with its ZIP |
| `mise run crawler-<name> -- --refresh` | asks the servers first, and downloads and runs only if a file changed (see [Politeness](#politeness)). After a change in the code, run it without `--refresh`. Add `--force` to download everything again |
| `mise run pipeline-updates` | asks the sources whether there is something new: a later edition or a changed file. It downloads nothing and needs no key; `-- NAME` asks for one crawler or Field (see [Update the data](#update-the-data)) |
| `mise run pipeline-verify` | compares the crawler outputs with a second official source (see [Verify the data](#verify-the-data)); `-- NAME` for one crawler or Field |
| `mise run crawl-all` | runs every crawler, one after another, and stops at the first failure |
| `mise run pipeline-build` | builds the database for the demo PK set, and says in the same way how it differs from the database that was there |
| `mise run pipeline-build -- --pk-set full` | builds it for all 42,730 ZIPs (or `--pk-set path/to/pks.csv`; the file may not be named `demo.csv` or `full.csv`) |
| `mise run pipeline-test` | runs the offline tests (no network) |

Without mise, `pip install -e ".[data]"` installs pytest (with the library and its requirements), and the
same commands are `python -m uszipcode.data check | crawl NAME | crawl --all | updates [NAME] | verify [NAME] | build`,
run from the repository root; `python -m pytest tests/data` runs the tests. What follows `--` in a mise command is added
as it is: `python -m uszipcode.data build --pk-set full`, `python -m uszipcode.data crawl NAME --refresh`. mise also sets
`PYTHONUTF8=1`. The pipeline reads and writes its files as UTF-8 without it; set it yourself on Windows if a command
cannot print a name (`UnicodeEncodeError`). Exit codes: 0 success, 2 registry /
contract / PK-set / verification problems, 1 download and file problems. Expected errors print one message without a
traceback.

Five crawlers need a free key, so `crawl-all` needs both keys:

- the four Census API crawlers (`census-dhc`, `census-acs5`, `census-acs5-history`, `census-decennial`) share
  one key (<https://api.census.gov/data/key_signup.html>), read from `$CENSUS_API_KEY` or `~/.census_key`;
- `zip-basics` needs a HUD token (<https://www.huduser.gov/hudapi/public/register>), read from
  `$HUD_API_TOKEN` or `~/.hud_token`.

A key is added to the request in memory only: it is never written to the cache, the manifest, the outputs
or an error message.

When the requirements of the library itself are not installed, every command first prints a line such as
`No module named 'sqlalchemy'`. It comes from `uszipcode/__init__.py`, which reports that the search engine
cannot be imported. The pipeline does not need the search engine and runs as usual.

Files (all in `data_pipeline/` at the repository root, outside the package):

- `data_pipeline/.cache/crawlers/<name>/`: raw downloads and `manifest.json` (url, bytes, sha256, time), also those of
  the references in `verify-<field>/`; ignored by git
- `data_pipeline/output/crawlers/<name>.csv` and `.json`: one row per ZIP (or ZIP and year) in the source; ignored by git
- `data_pipeline/output/db_<set>.sqlite`: the database; ignored by git
- `data_pipeline/output/db_<set>_simple.sqlite`: the simple release, a part of its columns; ignored by git
- `data_pipeline/output/db_<set>_coverage.json`: what each Field and crawler covers; the demo one is committed
- `data_pipeline/output/db_<set>.csv`: the same table as text, for reading and reviewing. It is written only
  for a PK set of at most 1,000 rows, so not for `full`; the demo one is committed
- `data_pipeline/output/zipcode_universe.csv`: the list of PKs, built by `mise run zipcode-universe`; ignored by
  git (42,730 rows), it goes with the release. Its summary, `zipcode_universe_summary.json`, is committed

## The database

`db_<set>.sqlite` has one table, `zipcode_data`, with one row per ZIP:

| Columns | Stored as |
|---|---|
| `zipcode` | TEXT, the primary key |
| one per Field, in catalog order | INTEGER, REAL or TEXT; NULL means "no value" |
| `polygon` (a compressed Field) | BLOB: `zlib.compress` of the UTF-8 GeoJSON text. This is what `CompressedJSONType` of `sqlalchemy_mate` reads, the type of `polygon` in 2.x |
| one per history Field, `<field>_by_year` | TEXT: a JSON object of the values by year, `{"2011":13642,"2012":14304}`, years ascending. A year without a value is left out; a ZIP without any value has NULL |

```python
import json, sqlite3, zlib

con = sqlite3.connect("data_pipeline/output/db_demo.sqlite")
by_year, polygon = con.execute(
    "SELECT acs_population_by_year, polygon FROM zipcode_data WHERE zipcode = '20037'").fetchone()
json.loads(by_year)["2024"]                   # 13156
json.loads(zlib.decompress(polygon))["type"]  # 'MultiPolygon'
```

The history columns are plain JSON text, so SQLite can read them too:
`SELECT json_extract(acs_population_by_year, '$.2024') FROM zipcode_data`.

### The simple release

`db_<set>_simple.sqlite` is the small database: the same table `zipcode_data` with the same rows and a
part of the columns, `zipcode` and the Fields marked `simple=True`. `build` writes it from the rows it
has just written to `db_<set>.sqlite`, so the two files cannot differ, and a column is added to it by
adding `simple=True` to its Field. It has no history columns.

The 20 simple Fields are the columns of the 2.x `simple_zipcode` table that are Fields today (a test
compares the two lists):

`zipcode_type`, `major_city`, `state`, `county`, `lat`, `lng`, `timezone`, `land_area_in_sqmi`,
`water_area_in_sqmi`, `bounds_west`, `bounds_east`, `bounds_north`, `bounds_south`, `radius_in_miles`,
`population`, `population_density`, `housing_units`, `occupied_housing_units`, `median_home_value`,
`median_household_income`.

The 2.x table had three more columns, which are not Fields: `post_office_city`, `common_city_list` and
`area_code_list`.

## Crawlers and Fields

| Crawler | Source | Download | Fields |
|---|---|---|---|
| `zip-basics` | [HUD-USPS crosswalk](https://www.huduser.gov/portal/datasets/usps_crosswalk.html), Census [2026 Gazetteer](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2026_Gazetteer/) (ZCTA file and counties file), Census ZBP, uszipcode 2.x, BTS [NTAD Time Zones](https://services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/NTAD_Time_Zones/FeatureServer/0) | 6 files, 30 MB, token for HUD | `zipcode_type` (2.x only), `major_city`, `state` (HUD, else ZBP, else 2.x), `county` (HUD's main county with the Gazetteer name, else 2.x), `county_fips` (HUD), `county_list` (every county of the ZIP, as JSON), `lat`, `lng` (ZCTA internal point), `land_area_in_sqmi`, `water_area_in_sqmi`, `timezone` (the BTS zone at the ZCTA internal point, else at the internal point of the main county, else the zone of the state) |
| `zcta-geometry` | Census [TIGER/Line 2026 ZCTA](https://www2.census.gov/geo/tiger/TIGER2026/ZCTA520/) (full-resolution boundaries), Census [cartographic boundary file 2020 ZCTA, 1:500,000](https://www2.census.gov/geo/tiger/GENZ2020/shp/) | 2 files, 596 MB, no key | `bounds_west`, `bounds_east`, `bounds_north`, `bounds_south` (the box of each TIGER/Line record), `polygon` (GeoJSON of the generalized boundary; the last column) |
| `census-dhc` | 2020 Census DHC through the [Census Data API](https://api.census.gov/data/2020/dec/dhc.html) | 4 requests (at most 50 variables each), 31 MB, key | `population`, `housing_units`, `occupied_housing_units` and 10 distributions, 128 columns: `population_by_gender_*` (2), `population_by_age_*` (36), `children_by_age_*` (42), `population_by_race_*` (7), `families_vs_singles_*` (5), `households_with_kids_*` (2), `head_of_household_by_age_*` (16), `housing_type_*` (7, group quarters), `housing_occupancy_*` (4), `vacancy_reason_*` (7) |
| `census-acs5` | [ACS 5-year](https://api.census.gov/data/2024/acs/acs5.html), latest vintage (`YEAR = 2024`: 2020-2024, dollars of 2024) | 6 requests (at most 50 variables each), 36 MB, key | `median_age`, `median_home_value`, `median_household_income`, `median_rent`, each with its `_moe` (90% margin of error), `poverty_rate`, and 11 distributions, 128 columns: `owner_occupied_home_values_*` (11), `year_housing_was_built_*` (10), `rental_properties_by_number_of_rooms_*` (4), `monthly_rent_including_utilities_*` (28), `household_income_*` (7), `annual_individual_earnings_*` (40), `employment_status_*` (3), `means_of_transportation_to_work_*` (6), `travel_time_to_work_in_minutes_*` (8), `educational_attainment_*` (8), `school_enrollment_age_3_to_17_*` (3) |
| `irs-soi` | IRS [SOI ZIP Code Data](https://www.irs.gov/statistics/soi-tax-stats-individual-income-tax-statistics-zip-code-data-soi), latest tax year (`YEAR = 2023`) | 1 file, 40 MB, no key | for 11 income sources, the share of tax returns with it and the average amount among them (22 columns): `sources_of_household_income_*` (wages, business, partnership and S corporation, unemployment), `household_investment_income_*` (interest, ordinary and qualified dividends, capital gains), `household_retirement_income_*` (IRA distributions, pensions and annuities, Social Security) |
| derived | computed by `build` | none | `population_density` = `population` / `land_area_in_sqmi` (NULL where the land area is 0); `radius_in_miles` = half the diagonal of the `bounds_*` box |

History Fields (the columns `<field>_by_year`):

| Crawler | Source | Download | History Fields |
|---|---|---|---|
| `census-acs5-history` | ACS 5-year, every vintage 2011-2024 (the API has no ZCTA data in earlier 5-year files) | 14 requests, 33 MB, key | `acs_population`, `median_household_income`, `median_home_value`, `median_rent`, each with its `_moe` |
| `census-decennial` | Census 2000 and 2010 (Summary File 1, `P001001`) and 2020 (DHC, `P1_001N`) | 3 requests, 2 MB, key | `census_population` |
| `irs-soi-history` | IRS SOI ZIP Code Data, every tax year 2011-2023 (the IRS has no file of this form before 2011); the latest file is also the download of `irs-soi` | 13 files, 379 MB, no key | `tax_returns` (`N1`), `people_on_tax_returns` (`N2`), `average_income_per_return` (`A00100` x 1,000 / `N1`) |

Comparing years needs care. The year of an ACS value is the last year of its 5-year window, so
neighbouring years share four years of data, and dollars are of that year (not adjusted for inflation).
ZCTA boundaries change: ACS years up to 2020 use the 2010 ZCTAs, later years the 2020 ZCTAs, and each census
uses its own (the crawler outputs have 33,120 ZCTAs in each ACS year 2011-2020 and 33,772 or 33,774 from 2021;
32,038, 33,120 and 33,774 in the censuses 2000, 2010 and 2020). A code can therefore stand for a different
area in different years. The description of each history Field says which ZCTA set its years use; the IRS
values are by the ZIP on the tax return, not by ZCTA.

The year of an IRS value is the tax year. `tax_returns` counts returns: a couple filing jointly is one.
`people_on_tax_returns` is the number of taxpayers and dependents on them, which the IRS calls exemptions up
to 2017 and individuals from 2018; it is lower than the population, because not everybody files a return.
`average_income_per_return` is the adjusted gross income of all returns divided by their number, in dollars
of that year: an average, which a few very large incomes move far more than a median (20037 has $170,357
for 2022 and $290,902 for 2023). uszipcode 2.x had the second and the third under the names
`population_by_year` and `average_household_income_over_time`.

The Census values are ZCTA values: a ZIP without a ZCTA (PO box, unique, military) gets NULL. The IRS
values are by the ZIP taxpayers write on their returns; they cover returns, not households, and only taxable
amounts; ZIPs with fewer than 100 returns are pooled by the IRS and get NULL. The ACS
writes "not available" as negative codes (for example -666666666); they are read as NULL. The
distribution buckets are those of the research (issue #88), which were checked against reference values;
the modules were generated from its bucket definitions and the values below match it exactly. Where a
2.x name plus a bucket would pass 60 characters, the module has a shorter name and says which 2.x field
it stands for (`means_of_transportation_to_work`, `educational_attainment`).

The geometry is that of the 2020 ZCTAs, so a ZIP without a ZCTA has none.
`bounds_*` is the box of the full-resolution boundary, water included. `radius_in_miles` is half the
diagonal of that box (half the great-circle distance between its south-west and north-east corners): the
radius of the circle around the middle of the box that reaches its corners, so the whole ZCTA lies inside
that circle. A ZCTA with far-apart parts has a large one: 99503 in Anchorage has 141 miles, because its box
reaches 8 degrees to the west. `polygon` is GeoJSON text (longitude
first, 6 decimals) of the boundary as the Census Bureau generalized it for 1:500,000 maps; nothing is
simplified here. It is the last column, because it is by far the longest (up to 177,237 characters, for
99615). `timezone` is the standard-time zone of BTS (`Eastern`, `Central`, `Mountain`, `Pacific`, `Alaska`,
`Hawaii-Aleutian`, `Atlantic`, `Chamorro`, `Samoa`): it does not say whether a place observes daylight
saving time (Arizona is `Mountain`), and the research found 493 ZCTAs whose boundary touches a second zone.

About 29% of the ZIPs that HUD lists span more than one county. `county` and `county_fips` are the main
county: the one with the largest share of the ZIP's residential addresses, then of all its addresses, then
the lowest code. `county_list` has all of them, the main county first, as a JSON array:

```json
[{"county_fips":"47125","county":"Montgomery County","state":"TN","res_ratio":0.9108674928503336,"bus_ratio":0.5823353293413174,"oth_ratio":0.6936026936026936,"tot_ratio":0.8935663224781573},
 {"county_fips":"21047","county":"Christian County","state":"KY","res_ratio":0.08913250714966635,"bus_ratio":0.4176646706586826,"oth_ratio":0.3063973063973064,"tot_ratio":0.10643367752184273}]
```

This is 42223 (Fort Campbell), one of 4 ZIPs whose counties are in two states. `county` and `state` are the
name and state of the county in the Census Gazetteer; they are `null` for the 20 entries in Guam, the U.S.
Virgin Islands and the Northern Mariana Islands, which that file does not list. The four ratios are HUD's
shares of the ZIP's residential, business, other and all addresses in the county, untouched. A record with an
incomplete county code (9 of 54,570) is left out, as in `county_fips`. SQLite reads the column with
`json_each`: `SELECT z.zipcode FROM zipcode_data z, json_each(z.county_list) c WHERE json_extract(c.value, '$.county_fips') = '21047'`.

A zone needs a point, and the best point a ZIP has decides its `timezone`:

1. the internal point of its ZCTA (`lat`, `lng`);
2. without a ZCTA (PO box, unique and other ZIPs): the internal point of its main county, which is the HUD
   county, else the county that 2.x names;
3. without a county: its state, when the internal points of all counties of the state lie in one zone.

Steps 2 and 3 can be wrong where a county spans two zones. The ZCTA point, the county point and the county
of a ZIP are in three files, and one file belongs to one crawler (C8). This is why `zip-basics` reads the
Gazetteer ZCTA file and the time zones too, and why there is no crawler for the Gazetteer alone.
The shapefiles are read by a small reader in [`crawlers/zcta_geometry.py`](crawlers/zcta_geometry.py), with
the standard library only.

## Politeness

Enforced in [`fetch.py`](fetch.py), the only module that opens a URL; crawlers cannot change it, and
`zipcode_universe` downloads through it as well.

- A crawler declares whole files (1 to 100 per crawler), never one request per ZIP.
- A cached file is reused: no request, and the key is not even read. A crawler downloads once.
- Downloads run one at a time, 2 s apart (also from one crawler to the next in `crawl-all`), with a
  User-Agent that names this project.
- Retries only on connection errors, timeouts, 429 and 5xx: 5 attempts, waits of 5, 15, 45 and 90 s
  (`Retry-After` is honoured up to 300 s). Any other 4xx fails at once.
- A connection that drops in the middle of a file is resumed: the next request asks only for the missing
  bytes (HTTP `Range`, with `If-Range`, so a file that changed meanwhile comes whole again). An attempt that
  brought new bytes does not count as a failure; at most 30 requests per file.
- A body shorter than its `Content-Length` is treated as a dropped connection and resumed, so a file
  cut short by a connection that closed without an error is never cached.
- A bearer token (HUD) is sent only to the host of the declared URL: when the server redirects to
  another host, the request goes on without it.
- The body must start with the declared magic bytes (`PK\x03\x04` for a zip, `[[` for the Census API),
  so an HTML error page is never cached. A failed download keeps the previous file.
- `--refresh` asks first (HTTP `HEAD`) and downloads a file again only if its ETag or date is another one than
  at the last download. When nothing changed, the crawler does not run again and its output stays. The Census API
  and HUD give neither, so `--refresh` downloads their files again, at most once per 24 h.
  `--force` downloads everything without asking. There is no loop, schedule or watch mode.
- `pipeline-updates` makes only `HEAD` requests, one per URL and 0.5 s apart, and never sends a key.

## Checks

`check`, `crawl` and `build` first run every registry check and report all problems at once, each
with how to fix it:

| IDs | Checks |
|---|---|
| F1-F11 | Field names are snake_case, `zipcode` (and `year` for a history Field) is reserved, no duplicates, dtype is `int`/`float`/`str`, a description is given, an `extract` is given, the database fits SQLite's 2,000 columns (F7); only a `str` Field of `FIELDS` is compressed (F8); no history column `<field>_by_year` has the name of a Field (F9); no history Field is marked `simple` (F10); the limits of a validator belong to an `int` or `float` Field and allow at least one value, and a derived Field expects no number of values (F11) |
| C1-C9 | crawler names are kebab-case and unique; a crawler claims Fields and declares 1 to 100 downloads; filenames are safe and unique; URLs are `https://` and hold no key; a Secret is well formed; no URL is downloaded by two crawlers, except that a history crawler may download a file of one other crawler too (it cannot claim Fields of the main table, so `irs-soi` and `irs-soi-history` both read the latest IRS file) (C8); the year of an Edition is the one its crawler downloads (C9) |
| K1-K5 | every claim names a Field of the catalog (with "did you mean"; history crawlers claim from `HISTORY_FIELDS`), no Field is claimed twice, **no Field is left unclaimed** unless it is derived; a derived Field is claimed by no crawler (K4) and derives only from Fields before it in `FIELDS` (K5) |
| V1-V3 | (`check` and `verify` only) a Reference has values for Fields that a crawler fills or that are derived (V1), downloads no file that their crawler reads (V2), and has a possible tolerance and agreement, and limits and measures only for its own Fields (V3); its downloads follow C5-C7 |
| M0-M2 | `mise.toml` is valid, every crawler has its `crawler-<name>` task (the check prints the block to add), no task points to a missing crawler |
| N1-N4 | (`check` only) a note has the name of the module next to it and a SKILL that of its folder (N1), a note has its four sections and a SKILL a description (N2), every relative link leads to a file (N3) and every `mise run` names a task (N4), in the notes, the SKILLs and the READMEs |
| L1 | (`check` only) every module of `fields/`, `crawlers/` and `references/` is listed in its package's `MODULES` |

Before anything is written, the values read from the source rows are checked against the output contract:

| ID | Rule |
|---|---|
| D1 | no ZIP appears twice (after normalizing, e.g. `501` -> `00501`) |
| D2 | a Field can read its value: a missing source column or a value that cannot be converted is an error |
| D3 | values match the dtype (int is not bool, a float Field accepts an int) |
| D4 | a claimed Field is not NULL in every row (the source probably changed its header) |
| D5 | at least one usable row |
| D6 | no NaN or infinity |
| D7 | a history source row has a `year` (and a ZIP appears once per year) |
| D8 | a value is within the limits of its Field's validator |
| D9 | a Field has at least as many values as its validator expects (a history Field in every year) |

Keys that are not ZIPs (`00000`, text, the `HH`/`XX` codes of the 2000 census) are skipped and counted.
On any error nothing is written and the previous output stays. `build` also checks that each crawler
output exists (B1), matches the crawler's current claims and was made from the downloads the crawler
declares now (B2; a new `YEAR` in a crawler changes its URLs) and holds valid rows (B3), and says
which `mise run crawler-<name>` to run if not. Every derived value passes the same type rules and limits (B4).

## Result (run of 2026-11-09)

`mise run crawl-all` makes 49 requests the first time (about 1.15 GB; the TIGER/Line file alone is 529 MB
and took 10 minutes here, the 13 IRS history files 8 minutes) and 0 after that. A run from a fresh clone on
2026-11-10, before the IRS history (36 requests then), took 44 minutes in all and made 39 requests, because `zcta-geometry` needed 6 requests for the 3 files it had then (connections that
failed and were retried); every crawler output and the
demo and full databases came out byte-identical to the earlier run. The Census API does not always
return its rows in the same order, so the `sha256` of a few cached files (and with it
`db_demo_coverage.json`) changes from one download to the next, while the outputs do not.
`mise run pipeline-build` then writes
[`db_demo.csv`](../../data_pipeline/output/db_demo.csv): 3 rows x 321 columns (`zipcode`, 308 Fields, 12 history columns). Its first columns (the `county_list` cell is cut short here):

```
zipcode,zipcode_type,major_city,state,county,county_fips,county_list,lat,lng,timezone,land_area_in_sqmi,water_area_in_sqmi,bounds_west,bounds_east,bounds_north,bounds_south,radius_in_miles,population,...
10001,STANDARD,NEW YORK,NY,New York County,36061,"[{...}]",40.750649,-73.997298,Eastern,0.624,0.0,-74.010148,-73.984076,40.759686,40.743451,0.8832534157578589,32612,...
20013,PO BOX,WASHINGTON,DC,District of Columbia,11001,"[{...}]",,,Eastern,,,,,,,,,...
20037,STANDARD,WASHINGTON,DC,District of Columbia,11001,"[{...}]",38.892459,-77.053811,Eastern,0.732,0.231,-77.064696,-77.04624,38.910414,38.87131,1.4391841683262467,14945,...
```

20013 is a Washington, DC PO box ZIP: it has a type, a city, a state, a county (name, code and list) and the
time zone of that county, but no ZCTA and no IRS row, so its other 313 columns are NULL, the 12 history columns included. This is
expected, not an error. [`db_demo_coverage.json`](../../data_pipeline/output/db_demo_coverage.json)
counts it under `not_in_source` for the Fields of a crawler that does not list it, and under `empty_in_source`
for `lat`, `lng` and the two areas, because `zip-basics` lists it without a point. For 20037 the 2020-2024 ACS gives a median age of 30.4,
a median home value of $685,300, a median household income of $111,153 and a median rent of $2,538; in tax
year 2023, 81.2% of its returns had wages, averaging $128,954. Its population density is 20,417 people per
square mile, and its radius 1.44 miles (its box is 2.70 miles from north to south and 0.99 from east to west). The history columns of 10001 and 20037 hold 16 years (2000, 2010, 2011-2024): for 20037,
`census_population_by_year` is `{"2000":12642,"2010":14642,"2020":14945}`, and `tax_returns_by_year` starts
`{"2011":5316,"2012":4970,` and ends `"2023":5540}`.

With `--pk-set full` (42,730 ZIPs, no downloads; about 12 seconds; `db_full.sqlite` is 167 MB, of which
45 MB are the compressed boundaries, 138 MB as text, and 8 MB the county lists; `db_full_simple.sqlite` is 6.9 MB, 42,730 rows x 21
columns, each identical to the same column of `db_full.sqlite`):

| Fields | ZIPs with a value |
|---|---|
| `major_city`, `state` | 42,730 |
| `zipcode_type` | 42,724 (the 6 ZIPs newer than 2.x have none) |
| `county` | 41,866 |
| `county_fips`, `county_list` | 39,475 (HUD only); the lists hold 54,561 counties: 28,096 ZIPs have one, 8,298 two, 2,520 three, 561 four to seven |
| `timezone` | 41,905: 33,791 from the ZCTA point, 5,752 from the HUD county, 2,291 from the county 2.x names, 71 from the state |
| `lat`, `lng`, `land_area_in_sqmi`, `water_area_in_sqmi`, the 4 `bounds_*`, `radius_in_miles`, `polygon` | 33,791 |
| `population`, `population_density`, the housing counts and the 128 DHC distribution columns | 33,774 |
| the 128 ACS distribution columns | 33,772 |
| `poverty_rate`, `median_age`, `median_household_income`, `median_home_value`, `median_rent` | 32,878, 32,820, 30,547, 30,260, 25,751 |
| the 22 IRS income-source columns | 27,689 |

The 12 history columns hold 4,607,813 values for 34,241 PKs: `acs_population_by_year` has 466,292
(2011-2024, 33,971 PKs), `median_rent_by_year` 379,157, and `census_population_by_year` 98,748 (2000, 2010,
2020; 184 ZCTAs of the old censuses are not in the PK list). Each of the three IRS columns has 361,760
(2011-2023, 30,197 PKs, of which 27,330 have all 13 years and 2,251 only one; 2,205 are PO box ZIPs, which
have no Census values).

When the history moved into the main table and `polygon` was compressed, the new full database was compared
with the one before (tables `zipcode_data` and `zipcode_history`, `polygon` as text): the 306 other columns
of all 42,730 rows are identical, every boundary decompresses to the same text, and the JSON columns hold
exactly the 3,522,533 values of the 532,117 rows of the old history table.

Checked against earlier work in November 2026, with the Gazetteer and TIGER/Line of 2025. In the 2026 editions, in use since
2026-12-22, some points, areas and boxes are different, and so are `population_density` and `radius_in_miles`:

- `major_city`, `state` and `zipcode_type` match `zipcode_universe.csv` row by row.
- The 4,323,072 DHC distribution values (33,774 ZCTAs x 128 columns), `water_area_in_sqmi` and
  `occupied_housing_units` match the research database exactly.
- `census-acs5` was also run once for the 2019-2023 vintage, the one the research used: its 4,322,816
  distribution values (33,772 ZCTAs x 128 columns) and the 9 median, margin and poverty columns match the
  research database exactly. The committed outputs use 2020-2024.
- `irs-soi` was also run on the tax year 2022 file the research used: its 303,468 shares and 303,468
  averages (27,588 ZIPs x 11 sources) match the research database exactly. The committed outputs use 2023.
- `population_density` matches the research database for all 39,558 of its ZIPs, NULLs included.
- `radius_in_miles` against 2.x, which did not document its column and stored whole miles (below one mile,
  multiples of 300 feet): 32,907 ZIPs have a value in both, and for 26,281 of them (80%) the new value is
  within one mile or 25% of the 2.x value; the middle 80% of the ratios 2.x / new lie between 0.70 and 1.40
  (median 1.02). The radius of a circle with the area of the ZCTA, the other definition tried, is that
  close for 19%. 2.x values such as 13 miles for 23884 (a box of 1.5 miles) cannot be reproduced.
- The history crawlers match the research history tables: 466,292 ACS rows (3,730,336 values) exactly, and
  98,932 census rows exactly; the research also kept 1,140 census rows whose codes are not ZIPs (`006HH`,
  `006XX`: water and unassigned areas of the 2000 census), which the crawler skips.
- The 4 `bounds_*` of TIGER/Line 2025 and `timezone` match the research database exactly for all 33,791 ZCTAs
  (the research read the same TIGER/Line and BTS files with shapely). The TIGER/Line internal point, with 7 decimals,
  is `lat`/`lng` of the Gazetteer of the same year, with 6, for every ZCTA (they differ by at most half a unit of the sixth
  decimal), and `timezone` is the zone at `lat`/`lng`. Every internal point lies inside its box. The research
  simplified the full boundaries itself (about 30 m);
  `polygon` uses the Census generalized file instead: 5,954,485 points (the research had 6,097,831), every
  ring oriented as RFC 7946 asks, and an area (in degrees, converted at the ZCTA's latitude) within 0.973 to
  1.005 of the Gazetteer land + water area for 90% of ZCTAs (median 1.001). For 47 ZCTAs on coasts and islands
  (for example 02668 and 04108) the internal point falls just outside the generalized shape.
- `timezone` of the ZIPs without a ZCTA, against 2.x, which had IANA names (`America/Chicago` is `Central`
  here): when the county and state steps were added, the 33,791 zones from a ZCTA point and the 316 other
  columns stayed identical, and 8,114 ZIPs got a zone. 8,100 of them have a zone in 2.x, and 8,098 have the
  same one (the two others are in Texas and Idaho, in counties with two zones). For comparison, the zones
  from a ZCTA point agree with 2.x for 33,775 of 33,788. The 825 ZIPs still without a zone are the 787
  military ZIPs (`AE`, `AP`, `AA`), which are not in a U.S. zone, and 38 others, mostly in the island areas.
- The IRS history against the 2.x comprehensive database, which has the tax years 2005-2018: for the
  221,288 pairs of ZIP and year that both have (2011-2018), `people_on_tax_returns` equals the 2.x
  `population_by_year` in every one, and `average_income_per_return` equals the 2.x
  `average_household_income_over_time` to the dollar in every one. The 2.x name was misleading: its
  "population" is the IRS count of people on tax returns (6,320 for 20037 in 2018, where the 2020 census
  counts 14,945 people). When the three columns were added, the 318 other columns stayed identical.
- `county_list`: when it was added, the 317 other columns stayed identical. It holds every HUD record with a
  5-digit county code (54,561 of 54,570), its first element is `county_fips` and `county` for all 39,475 ZIPs,
  and `tot_ratio` adds up to 1 in every list.
- `county_fips` differs from the research database for 10 ZIPs. For 9 of them HUD gives only a 2-digit
  state code (island areas such as 96799, and 77352), which is now NULL. For 51603 two counties tie
  exactly, and the lower code is taken.

The 17 ZCTAs in the 2026 Gazetteer but not in the 2020 DHC are in the island areas (U.S. Virgin Islands
008xx, Guam, the Northern Mariana Islands and American Samoa), which the DHC file does not cover.

The registry is not tied to these numbers: the tests build fake registries of 1 PK / 1 Field /
1 crawler, 3 / 5 / 2, 30 / 10 / 4, 300 / 64 / 8 and 5 / 300 / 3 and run check, crawl, build and refresh on each.

## Update the data

Nothing runs by itself. The SKILL [`update-data`](../../.claude/skills/update-data/SKILL.md) has the whole way. Once a quarter, ask
what is new:

```
mise run pipeline-updates
```

It takes about 40 seconds for all crawlers, downloads nothing and needs no key. For one crawler or one Field, add its
name: `mise run pipeline-updates -- median_household_income`.

| It says | It means | What to do |
|---|---|---|
| `NEW` | a later edition is published under its own URL | set the new year in the crawler (table below), then `mise run crawler-<name>` |
| `CHANGED` | the file in use was replaced at the same URL | `mise run crawler-<name> -- --refresh` |
| `GONE` | the file in use is no longer at its URL | find where the source moved, and change the URL in the crawler |
| `NO ANSWER` | a server did not answer; the exit code is 1 | run it again later |
| `latest`, `same` | nothing new | nothing |
| `unknown` | the server gives no date (Census API, HUD), so a replaced file cannot be seen | Census API: nothing, unless the Census Bureau announces a correction of that year. HUD publishes every quarter at the same URL: `mise run crawler-zip-basics -- --refresh` |
| `not here` | not downloaded on this computer yet | nothing: the first run of the crawler gets it |

The year in use is one constant at the top of the crawler; the URLs and the file names follow from it:

| Source | Constant | The last editions and the dates of their files |
|---|---|---|
| Census Gazetteer (points and areas of ZCTAs and counties) | `GAZETTEER_YEAR` in [`zip_basics.py`](crawlers/zip_basics.py) | 2024: 2024-08-30, 2025: 2025-09-10, 2026: 2026-09-08 |
| Census ZIP Code Business Patterns | `ZBP_YEAR` in [`zip_basics.py`](crawlers/zip_basics.py) | 2022: 2024-06-27, 2023: 2025-06-26 |
| ACS 5-year | `YEAR` in [`census_acs5.py`](crawlers/census_acs5.py) **and** `LAST_YEAR` in [`census_acs5_history.py`](crawlers/census_acs5_history.py) | 2024: planned for 2026-01-29 ([schedule](https://www.census.gov/programs-surveys/acs/news/data-releases/2024/release-schedule.html)) |
| IRS SOI | `YEAR` in [`irs_soi.py`](crawlers/irs_soi.py) **and** `LAST_YEAR` in [`irs_soi_history.py`](crawlers/irs_soi_history.py) | 2021: 2024-02-27, 2022: 2025-02-14, 2023: 2026-10-28 |
| Census TIGER/Line (529 MB) | `TIGER_YEAR` in [`zcta_geometry.py`](crawlers/zcta_geometry.py) | 2025: 2025-09-23, 2026: 2026-10-07 |

`pipeline-updates` prints the edition in use. The dates show when in the year an edition comes: after an update, add the new
one. The file of the old edition stays in `data_pipeline/.cache/`; nothing reads it any more, so it can be deleted.

Each source can move on its own. The 2026 Gazetteer moved 7,692 of the ZCTA points (`lat`, `lng`): as long as TIGER/Line was
that of 2025, they were not its internal points, but each lay inside its box (`bounds_*`). Since 2026-12-22 both are of 2026.

A test fails if only one of two paired constants is changed. The crawler checks the new file before it replaces the
old output (rules D1-D9): a renamed column, another unit or half a file stops it. Then
[verify the data](#verify-the-data), and `mise run pipeline-build` puts the new values into the database.

The list of ZIP codes itself, the PKs, is not part of this: [`zipcode_universe`](zipcode_universe/README.md) has its own sources
and is run on its own.

### The updates so far

What a new edition changed the last time is what to expect the next time. Every update adds a row; a Field with a note has
its own table at the end of the note.

| Date | Source | Rows | Values changed | Checked |
|---|---|---|---|---|
| 2026-12-22 | Census Gazetteer, 2025 to 2026 | none new or gone (33,791 ZCTAs) | `lng` 7,550, `lat` 7,485, `land_area_in_sqmi` 2,028 (34 by more than 1%), `water_area_in_sqmi` 793. 325 points moved more than a mile, the farthest 38 miles (99768). Derived: `population_density` 2,028 | `pipeline-verify`: 33,572 land areas (99.35%) within 1% of the second source. The four columns equal the raw file, cell by cell |
| 2026-12-22 | Census TIGER/Line, 2025 to 2026 | none new or gone (33,791 ZCTAs) | `bounds_south` 115, `bounds_west` 106, `bounds_north` 104, `bounds_east` 90: 415 values in 338 ZCTAs, 401 of them by at most 0.001 degrees, the largest by 0.015 degrees or half a mile (the east edge of 99827). Derived: `radius_in_miles` 338, by at most 0.16 miles. `polygon` has one edition only, that of 2020 | no second source yet. Apart from the pipeline code: every box equals the box of the points of its record, and the internal point, land area and water area in the file are those of the 2026 Gazetteer, for all 33,791 |

## Verify the data

A crawler can write wrong values that look right: the next column of the table, the file of last year, or values one
row off all have the right type and size. So a Field can name a second official source, its Reference, and

```
mise run pipeline-verify
```

compares the two ZIP by ZIP (`-- NAME` for one crawler or Field). It prints the share of ZIPs that agree and the largest
differences, and for a crawler also the Fields that have no second source yet. It fails, with exit code 2, if fewer agree than
the Reference asks for. Where there is no second source, it says that nothing was compared; that is no failure. The first run
downloads the second sources (18 MB, 7 MB and three times 1 MB, no key).

| Field | Its crawler reads | Compared with | Must agree |
|---|---|---|---|
| `median_household_income`, `median_household_income_moe` and the latest year of their history | the Census Data API | the ACS Summary File, one text file for the whole country | all, exactly |
| `land_area_in_sqmi` | the Census Gazetteer, in square miles | the 2020 Census relationship file, in square meters | 98%, within 1%: the Census corrects water and land every year |
| `bounds_west`, `bounds_east`, `bounds_north`, `bounds_south` | the box of each record of the TIGER/Line file | the Census Gazetteer of the same year: the internal point of each ZCTA | all: the point lies in the box |
| `radius_in_miles` | nothing: `build` computes it from the `bounds_*` | the Census Gazetteer of the same year: the land and water area of each ZCTA | all: the circle around the box is at least as large as the ZCTA |
| `polygon` | the cartographic boundary file of 2020 | the Census Gazetteer of 2021: the land and water area of each ZCTA | 90%, within 1%: the area of the polygon. It ends at the shore and is drawn for a map |

A second source need not have the value itself. The Gazetteer has no box, but a point that must lie in it. So the Reference of the
`bounds_*` gives a limit: the west and the south edge are `at_most` the point, the east and the north edge `at_least`. No source
has a boundary a second time, so the Reference of `polygon` names a `measure`: the area of the polygon is compared with the area
in the Gazetteer. And a derived Field is in no crawler output: `pipeline-verify` computes it as `build` does, from the outputs of
the crawlers of its inputs.

How many agreed, edition by edition, is at the end of the note of each Field.

To see what it finds, the real values (incomes of 2020-2024, areas of the 2025 Gazetteer, boxes of TIGER/Line 2026 and their
radii, polygons of 2020) were broken on purpose. The validators stop some of these mistakes and `pipeline-verify` most of the
others. What neither of them notices is in the table too:

| Mistake | `crawl` | `pipeline-verify` |
|---|---|---|
| incomes one row off | does not notice | 0.05% agree |
| incomes of the year before | does not notice | 0.37% agree |
| margin of error instead of the income | stops (D8) | 0% agree |
| one income wrong by one dollar | does not notice | 99.99% agree, 100% needed |
| areas one row off | does not notice | 0.72% agree |
| water area instead of land area | does not notice | 0.03% agree |
| areas in km2 | stops (D8) | 0% agree |
| 1,000 areas missing | stops (D9) | 96.5% agree, 98% needed |
| boxes one row off | does not notice | 54% to 60% of the points on the right side of each edge, 100% needed |
| west and east the wrong way round | does not notice | 0% on these two edges |
| longitude and latitude the wrong way round | stops (D8) | 0.02% on two of the edges |
| one box of 33,791 is that of its neighbor | does not notice | 33,790 of 33,791, all needed |
| every box half a degree too large, or the boxes of the 2025 edition | does not notice | does not notice: every point lies in them too |
| radii one row off | does not notice | 78.12% are at least their limit, 100% needed |
| half of each radius | does not notice | 19.83% |
| radii in kilometers, or twice each radius | `build` of all ZIPs stops (B4) at the 2 or 7 largest; not a build of the demo set | does not notice: a larger radius is above its limit too |
| a radius that is 20% too small | does not notice | does not notice: the closest radius is 25% above its limit |
| polygons one row off | does not notice | 0.68% of the areas agree, 90% needed |
| a hole counted as land, or only the first part of every `MultiPolygon` | does not notice | 88.56%, or 87.15% |
| coordinates with three decimals instead of six | does not notice | 83.36% |
| half of the polygons | stops (D9) | 45.43% |
| polygons mirrored or moved to the east, or 100 of them missing | does not notice | does not notice: the same areas, or 90.79% |

Two sources of the same agency can share a mistake; this is a check of the pipeline, not of the Census.

## Add a column

The SKILL [`add-field`](../../.claude/skills/add-field/SKILL.md) has the whole way, with the second source and the note. The steps
for the code, **from a source that already has a crawler** (for example, another DHC variable):

1. Add `fields/<name>.py` (copy [`land_area_in_sqmi.py`](fields/land_area_in_sqmi.py)), with examples of
   the source row and a validator. Choose limits that every correct value meets and a broken column does not
   (another unit, a new special code, half a file), and say in the module where they come from.
2. List the module in `MODULES` in [`fields/__init__.py`](fields/__init__.py); its place there is its column position.
3. Add the module to the crawler's `field_names(...)`, and request the source column if the download
   does not include it yet (for `census-dhc` and `census-acs5`, add the variable to `REQUESTS`; a test
   fails if a Field reads a variable that is not requested).

**A group of columns** (one distribution): the same, with one module whose `FIELDS` is built by
`field_group`, one Field per bucket (copy [`population_by_age.py`](fields/population_by_age.py)).

**Computed from other columns:** a Field module with `inputs` (copy
[`population_density.py`](fields/population_density.py) or [`radius_in_miles.py`](fields/radius_in_miles.py)),
listed after its inputs in `fields/__init__.py`; no crawler claims it.

**Also in the simple release:** add `simple=True` to the Field.

**A history column:** the same steps in [`fields/history/`](fields/history), claimed by a
history crawler, whose `parse()` puts the `year` in each source row (copy
[`census_acs5_history.py`](crawlers/census_acs5_history.py)).

**From a new source:**

1. Add `crawlers/<name>.py` (copy [`irs_soi.py`](crawlers/irs_soi.py)): downloads, `parse()`, `CRAWLER`, and an
   `Edition` if the source publishes a new file every year.
2. List it in `MODULES` in [`crawlers/__init__.py`](crawlers/__init__.py).
3. Run `mise run pipeline-check` and add the task block it prints to `mise.toml`.
4. Add a parser test with a few real rows (see [`test_db_crawlers.py`](../../tests/data/test_db_crawlers.py)).

Forgetting a step fails `mise run pipeline-check` or the tests (L1, K1, K3, K5, M1 or D2).

## Decisions

Taken as defaults while the maintainer reviews; the maintainer's branch has the final word.

| # | Question | Decision | Status |
|---|---|---|---|
| 1 | Does `crawler-<name>` download again? | No: it reuses the cache and parses again; `-- --refresh` asks the servers first and downloads and runs only what changed (see [Politeness](#politeness)) | done |
| 2 | How are distributions stored? | One Field per number, generated by `field_group` in one module | done: the 21 distributions of the research, 256 columns |
| 3 | How is history stored? | The main table holds the latest year; history goes to a separate table. 256 numbers over 14 years would be 3,584 columns, and SQLite allows 2,000 | replaced by the maintainer's decision below: the crawler outputs keep one row per (zipcode, year), and `build` folds them into one JSON column per history Field of the main table. ACS 2011-2024, the censuses 2000-2020 and the IRS tax years 2011-2023 are in it |
| 4 | Where does the full database go? | A GitHub release asset, as in 2.x; git has only the demo. `zipcode_universe.csv` goes with it (git has its summary) | not published; waits for the Fields |
| 5 | Are city, state and ZIP type Fields? | Yes, claimed by `zip-basics`, which falls back HUD, ZBP, 2.x | done |
| 6 | Which Python? | 3.11+ for `uszipcode/data/` only; `mise.toml` pins 3.12 and `pipeline-setup` installs pytest | done |
| 7 | CI? | A separate workflow, [`data_pipeline.yml`](../../.github/workflows/data_pipeline.yml), runs these tests on the `dev-jcw591*` branches; the existing workflow is unchanged | done |
| 8 | Island areas? | NULL for now. To add them later, `census-dhc` gets 4 more downloads (a Field has one crawler, so not a new crawler); the 4 island APIs list a ZCTA level, not tried yet | done (NULL) |
| 9 | `major_city` case? | Upper case, as HUD and ZBP write it (2.x stored title case). Title case is a matter of display, and is easy to get wrong (McKinney, St. Louis) | done |
| 10 | `zipcode_type` source? | The 2.x values: no free government source has the type. The 6 ZIPs newer than 2.x have none | done |
| 11 | Is a Census key required? | Yes (it is free). Keyless calls are limited per IP per day, so a crawl may not finish | done |
| 12 | Does the JSON say which ZCTA set a history value uses? | No: the set follows from the source and the year, and the description of each history Field says which (the maintainer asked for it on 2026-11-22; see [Crawlers and Fields](#crawlers-and-fields)) | done |
| 13 | How detailed is `polygon`? | The Census generalization for 1:500,000 maps; nothing is simplified here | done |
| 14 | 529 MB for the four `bounds_*`? | Yes: the TIGER/Line file is downloaded once per edition, and its box is exact (that of 2025 matches the research for all 33,791 ZCTAs) | done |
| 15 | What is `radius_in_miles`? | Half the diagonal of the `bounds_*` box, a derived Field. It is the definition that comes closest to the 2.x values (see [Result](#result-run-of-2026-11-09)) | done |
| 16 | Which columns has the simple release? | The 2.x simple columns that are Fields. `county_fips` is new in 3.0 and is not in it. The table is `zipcode_data`, as in the full database (`simple_zipcode` in 2.x) | done |
| 17 | The other 2.x fields? | `common_city_list`, `area_code_list`, `source_of_earnings` and `neighborhood` have no free government source and are not Fields. `post_office_city` is not stored: in 2.x it was `major_city`, a comma and `state` in one text (for 33,013 of its 33,104 values). `nearby_zipcodes` can be computed at query time from `lat` and `lng`. `schools` is left for later | not Fields |
| 18 | Time zone of a ZIP without a ZCTA? | The zone at the internal point of its main county (HUD, else the county 2.x names), else the zone of its state when the whole state is in one zone. It is one Field of one crawler: `zip-basics` took over the Gazetteer ZCTA file and the time zones (see [Crawlers and Fields](#crawlers-and-fields)) | done: 41,905 ZIPs have a zone, 33,791 before |
| 19 | One county per ZIP? | `county` and `county_fips` keep the main county, and `county_list` has all of them as a JSON array in the same row, with HUD's address shares. It is a column and not a second table, because the product is one wide table (see [Crawlers and Fields](#crawlers-and-fields)) | done: 39,475 ZIPs, 54,561 counties |
| 20 | IRS history? | Three history Fields from the 13 yearly files, 2011-2023: `tax_returns`, `people_on_tax_returns` and `average_income_per_return`. The income sources by year are not added: they would be 22 more JSON columns | done: 361,760 values each; the last two equal 2.x in all 221,288 common values |
| 21 | Does `zipcode_universe` download by itself? | No: its five files go through `fetch.py`, like those of the crawlers (cached with a manifest, resumed, checked by their first bytes), and the HUD token is the one of `keys.py` | done: the list it built was byte-identical to the one committed then |

## Decisions of the maintainer (2026-11-10 and 2026-11-22)

| Decision | Status |
|---|---|
| All crawler and data-cleaning code lives in `uszipcode/data/`. It does not depend on the rest of `uszipcode`, and its product is the SQLite database | done: the code moved here from `data_pipeline/`, and the demo and full databases came out byte-identical |
| The product is one wide table with one row per ZIP. The values of a Field over time are one JSON structure in that row. The crawler stage may keep any shape | done: `db_<set>.sqlite` has the one table `zipcode_data`; a history Field `x` is the column `x_by_year`, a JSON object `{year: value}` (see [The database](#the-database)) |
| `polygon` stays in the main table, compressed | done: a zlib BLOB, 45 MB instead of 138 MB; the full database was 150 MB instead of 227 MB |
| The `simple` release has only a part of the columns | done: a Field with `simple=True` is also a column of `db_<set>_simple.sqlite`, which `build` writes from the same rows (see [The simple release](#the-simple-release)); 20 Fields, 6.9 MB for all ZIPs |
| The pipeline gets its own group of optional dependencies, `data`, in `pyproject.toml` | done: [`pyproject.toml`](../../pyproject.toml) has the extra `data` (pytest; the pipeline needs only the standard library). The extras `tests` and `docs` moved there from `setup.py`, because setuptools replaces the extras of `setup.py` with those of `pyproject.toml`; `requirements-doc.txt`, which only `setup.py` read, is gone. The rest of the metadata still comes from `setup.py`, and the wheel is the same apart from the new extra |
| Type hints in the modern style, since the pipeline needs Python 3.11+: `X \| None` and `tuple[str, ...]`, not `typing.Optional` and `typing.Tuple` | done: `list`, `dict`, `tuple`, `set` and `X \| None` instead of their `typing` names, and `Callable`, `Iterable`, `Mapping` and `Sequence` from `collections.abc`. Only the hints and the imports changed |
| The 42k-line `zipcode_universe.csv` does not live in git: a short summary file is enough there, and the full list goes with the release | done: git no longer tracks the CSV (it is in `data_pipeline/.gitignore`) and keeps `zipcode_universe_summary.json`. Until there is a release, `mise run zipcode-universe` builds the CSV, and `build --pk-set full` says so when it is missing. The one test that reads it is skipped where it has not been built, as in CI |

## Open questions for the maintainer

1. **The `data` dependency group.** Answered on 2026-11-22: add a `pyproject.toml` now, in its own commit.
   Done (see the table above).
2. **Two files of the library.** Answered on 2026-11-22: yes to both. Done: `.coveragerc` omits
   `uszipcode/data/*`, whose tests are skipped on Python 3.10 (the library's tests on 3.10, without
   `test_db.py`: 94% instead of 25%), and `requirements.txt` lists `botocore`, which `sqlalchemy_mate` 2.0.0.3
   imports (with only `requirements.txt` installed, `SearchEngine` can now be imported).
3. **The JSON structure of a history column.** Answered on 2026-11-22: yes, `{year: value}` as plain text
   (so that `json_extract` reads it), and three population columns, because they are different numbers:
   `census_population_by_year`, `acs_population_by_year` and `people_on_tax_returns_by_year` (the 2.x
   `population_by_year`). Done, with what was also asked: the description of each history Field says which ZCTA
   set its years use. ACS: the 2010 ZCTAs up to 2020, the 2020 ZCTAs from 2021. Censuses: each its own, so
   2000 uses the 2000 ZCTAs. IRS: the ZIP on the tax return, not a ZCTA. A test checks every history Field.
4. **Marking the values that are not from a government source** (your answer of 2026-11-22). A proposal:
   nothing is built yet, because both choices below change the columns.

   Where such values are today, for the full PK set (42,730 ZIPs). All of them are in `zip-basics`; every
   other Field comes from a government source only.

   | Field | from a government source | from uszipcode 2.x | none |
   |---|---|---|---|
   | `zipcode_type` | 0 | 42,724 | 6 (the ZIPs newer than 2.x) |
   | `major_city`, `state` | 39,821 (HUD 39,484, else ZBP 337) | 2,909 | 0 |
   | `county` | 39,455 (HUD) | 2,411 | 864 |
   | `timezone` | 39,546 (the BTS zone at the ZCTA point 33,791, at the point of the HUD county 5,752, of the ZBP state 3) | 2,359 (a BTS zone, but at the county that 2.x names 2,291, or of the state that 2.x names 68) | 825 |

   **a. How a row says it.** Proposed: a column `<field>_source` next to each of these five Fields, in the
   full and the simple release, filled in every row. Its value names the source: `hud`, `zbp`, `zcta_point`,
   `hud_county_point` or `zbp_state` for a government source, and a label that starts with `uszipcode_2x` or
   `inferred` for the others. So `WHERE major_city_source LIKE 'uszipcode_2x%'` finds every 2.x value, and
   when 2.x is dropped later, its values become NULL together with their source. The descriptions of the five
   Fields say it too. One helper in `core` would make a Field and its `_source` Field from one list of
   (source column, label), so the two cannot disagree; `build` does not change. The alternatives: one JSON
   column with only the values that are not from a government source (`{"zipcode_type": "uszipcode_2x"}`,
   which, because of `zipcode_type`, would be in almost every row), or only the descriptions (they cannot
   say which rows).

   **b. `zipcode_type` of a ZIP that 2.x does not have** (6 today, more with each HUD quarter). You agreed
   to infer it from the HUD address flags, marked as inferred. Compared with the 2.x type of every ZIP that
   has both, the rule works for two types only. Of the ZIPs it would call STANDARD (HUD lists residential
   addresses), 82% are STANDARD in 2.x and 18% PO BOX; MILITARY, by prefix, is right for all 787. But of
   those it would call UNIQUE (HUD lists no residential address), 35% are UNIQUE, and of those it would call PO BOX
   (in neither HUD nor the ZCTAs), 38% are PO BOX: the flags do not separate the two (the business-only ZIPs
   are 52% UNIQUE and 46% PO BOX). Proposed: infer only STANDARD and MILITARY (`zipcode_type_source` =
   `inferred_hud_residential` or `inferred_military_prefix`) and leave the others NULL. For the 6 ZIPs:
   77352, 84048 and 85144 would be STANDARD; 18768, 90140 and 90205 (business addresses only) would stay
   NULL. The alternative: infer UNIQUE and PO BOX as well, marked the same way.
