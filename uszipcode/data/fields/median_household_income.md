# median_household_income

Columns: `median_household_income` and `median_household_income_moe`, and both by year:
`median_household_income_by_year`, `median_household_income_moe_by_year`.

| Part | Code | Command |
|---|---|---|
| 1. Definition | [`median_household_income.py`](median_household_income.py), [`history/median_household_income.py`](history/median_household_income.py) | `mise run pipeline-check` |
| 2. Crawler | [`census_acs5.py`](../crawlers/census_acs5.py), [`census_acs5_history.py`](../crawlers/census_acs5_history.py) | `mise run crawler-census-acs5`, `mise run crawler-census-acs5-history` |
| 3. Updates | `YEAR` and `LAST_YEAR` in the two crawlers | `mise run pipeline-updates -- median_household_income` |
| 4. Verification | [`references/median_household_income.py`](../references/median_household_income.py) | `mise run pipeline-verify -- median_household_income` |

## 1. Definition

Half of the households of the ZCTA have a higher income, half a lower one. It is the American Community Survey (ACS)
5-year estimate of table B19013, in dollars of the last of the five years: 2024 means 2020-2024. `_moe` is the margin of
error: the true value lies within plus or minus this amount with a probability of 90%.

The values are whole dollars. By year they are JSON text, for example `{"2011":67795,"2012":76138, ...}`.

- **NULL** has two reasons: the ZIP has no ZCTA (58% of the PO box ZIPs have none), or the Census gives no estimate, because too few
  households answered or the margin of error is larger than the median. In 2024, 30,547 of the 33,772 ZCTAs of the ACS have a value.
- **2499 and 250001 are codes, not amounts**: "below $2,500" (15 ZCTAs in 2024) and "above $250,000" (118). These ZCTAs, and only
  they, have an income without a margin of error.
- **Do not compare years without care**: the dollars are not adjusted for inflation, two neighbouring years share four of their
  five years, and the ZCTAs changed between 2020 and 2021.

The validator allows 2,499 to 250,001 for the income and 0 to 1,000,000 for the margin of error, and expects at least 29,000
values, in every year. The reasons are in the module.

## 2. Crawler

The Census Data API returns all ZCTAs in one request. `census-acs5` asks for the latest vintage, together with its other
variables; `census-acs5-history` makes one request per year. Both need the free Census key (see
[Run](../README.md#run)).

- A request may have at most 50 variables, so `census_acs5.py` splits them in `REQUESTS`.
- Every value comes as text, below a header row, and the order of the rows changes from one download to the next: read by column
  name and ZCTA, never by position.
- "Not available" is a large negative number: -666666666 for the estimate, -222222222 (too few answers) or -333333333 (the
  median is one of the two codes above) for the margin of error
  ([list](https://www.census.gov/data/developers/data-sets/acs-1year/notes-on-acs-estimate-and-annotation-values.html)).
  `census_int` turns them into NULL. The validator stops a new code above its highest value.
- The 5-year files before 2011 have no ZCTAs in the API.
- The key is a parameter of the URL. Only `fetch.py` adds it, in memory: never write it into a URL, a file or a message.

## 3. Updates

One new vintage per year. The last one, 2020-2024, was planned for 2026-01-29; the one of 2021-2025 has no date yet.
`pipeline-updates` reports it as `NEW` as soon as the API answers for that year. The API gives no date for its files, so a
correction of a published vintage cannot be seen.

Set `YEAR` in `census_acs5.py` and `LAST_YEAR` in `census_acs5_history.py` to the new year (a test compares the two), and run both
crawlers. The second source of part 4 follows `YEAR` by itself.

Expect nearly every value to change: of the 2023 and the 2024 vintage only 0.37% of the incomes are equal. The numbers of values
stay close: 30,547 in 2024 is the lowest of all years. The two codes have been the same in every vintage since 2011. If the Census
changes one, the crawler stops with D8: look the new code up before changing the limit.

## 4. Verification

The second source is the ACS Summary File: one text file per table for the whole country, with the same estimates under other
column names. Every value must be equal, in the main columns and in the last year of the history. The earlier years are not
compared with it.

- **Nearly all values differ**: the two files are of different vintages, or a column was mixed up.
- **A few differ**: the Census corrected one of the two files. Run the crawlers with `-- --refresh`, delete the folder
  `data_pipeline/.cache/crawlers/verify-median_household_income`, and compare again.

| Vintage | Equal to the second source |
|---|---|
| 2024 | 30,547 of 30,547 incomes, 30,414 of 30,414 margins of error |
