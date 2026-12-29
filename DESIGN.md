# UK Water Reservoir Monitor: design

UK reservoir levels in Home Assistant, kept separate by country and built like `ha-gas-storage-monitor`. No API key.

The first release is England only. Scotland follows if Scottish Water allows it. Wales and Northern Ireland follow only if a dependable source turns up.

Status: v0.1.4, 29 December 2026. England is complete. Scotland is on hold.

## Countries

One integration, one device per country. Each country has its own source, update schedule, week ending date and checks, so a failure in one never affects another.

| Country | Source | Detail | Status |
|---|---|---|---|
| England | Environment Agency weekly report | National figure plus 31 reservoirs and groups | Tested on 23 weeks |
| Scotland | Scottish Water weekly page | National figure plus North, South, East and West. No single reservoirs | Blocked: the site refuses automated requests, and the reuse terms are not confirmed |
| Wales | None found | | Not planned yet |
| Northern Ireland | None found | | Not planned yet |

There is no UK total. The sources use different dates and do not give capacities, so an average would be misleading.

Dee System, Vyrnwy, Clywedog and Elan Valley Group are in Wales but stay under England, because they supply England and come from the Environment Agency map. Their names are marked "(Wales)".

## England source

Environment Agency "Dry weather and drought in England" weekly report on GOV.UK.

| Data | Where in the report | How it is read |
|---|---|---|
| Percent full, 31 reservoirs and groups | Reservoir map | PNG inside an SVG, read by pixel |
| Seasonal band, exceptionally low to exceptionally high | Reservoir map | Circle colour, exact match |
| England percent full, gap vs average | Report text | Pattern match on the prose |
| Counts under 50% and exceptionally low | Report text | Used to check the map |

## Evidence

Tested on every weekly map from 21 July to 22 December 2026 (23 weeks).

- 22 maps are PNGs with an identical layout: 31 circles, positions within 1 pixel.
- 21 July is a vector file with real text.
- 1,364 of 1,364 digits read correctly when each week was tested using samples from the other weeks only.
- Counts agree with every report that states them (17 weeks under 50%, 22 weeks exceptionally low), after allowing for rounding (49.6 is drawn as 50).
- 100%: tested on the February 2026 monthly map, which has 14. It is the same drawing as a smaller JPEG. Scaled up, 9 read as 100, 5 stay unread and none read wrong. No weekly map has shown 100 yet.

## Sensors

### England

1. **England percent full** (%)
2. **England vs average** (percentage points)
3. **Reservoirs under 50%** (count, from the map)
4. **Reservoirs exceptionally low** (count, from the map)
5. **Week ending** (date)
6. **One per chosen reservoir** (%), with attributes `band`, `change` and `week_ending`. `change` is in points since the week before, and empty if that week is missing

### Scotland

1. **Scotland percent full** (%)
2. **Scotland vs average** (percentage points)
3. **North, South, East and West percent full** (%), with attributes `change` and `vs_average`
4. **Week ending** (date)

There is no "days of cover" for any country. Water is not pooled nationally, so a national figure would mislead.

## Setup

1. Choose countries. Default: England. This step arrives with Scotland: until then there is only one choice.
2. If England is chosen, pick reservoirs from the list of 31. Default: Lower Thames Group and Lower Lee Group.

Both can be changed later under Configure.

## Update cycle (England)

1. Every 12 hours, get the "Water situation reports for England" collection from the GOV.UK content API, pick the newest "Dry weather and drought in England" series, and get its report index.
2. Get the newest report's JSON. It is small, so it is read every time, which also picks up corrections. Take the week ending date from the map caption, not the file name, because file names vary. If the caption is missing or has no date (1 and 8 December 2026), use "week ending" in the text, but only if the text names a single week. Otherwise discard the week.
3. If the map address has changed, download the SVG whose file name contains "reservoir", decode the PNG and read it off the event loop.
4. Run the checks below, then publish.

## Checks before publishing (England)

**Whole map.** If any of these fail, keep the last good week and log a warning.

- The image is 2008 x 2008 and has 31 circles where expected (4 pixel tolerance).
- Every circle colour is an exact legend colour.
- If the report states the counts, they agree with the map. The under 50% count may fall anywhere between "below 50" and "50 or below".

**Single reservoir.** If a digit is not a close match, or not clearly closer than the next candidate, or the value is not 0 to 100, only that reservoir keeps its last value and date. The two count sensors then keep theirs too, and the count check is skipped for that week.

"100" is accepted only as exactly 1, 0, 0, read from a wider area inside the circle. A leading zero is refused, so a clipped 100 is never published as 0.

England figures are handled separately: if the text does not state them, or states two different values, they keep their last value and date. They are never calculated from the map, because the map has no capacities.

Last good values are stored, so they survive a restart even when GOV.UK is down.

If the last good map is more than 42 days old, raise a Home Assistant repair notice.

## History

Ship `reservoir_history.csv` (23 weeks x 31 reservoirs) and `england_history.csv` (26 weeks of report values) and import them on first setup, and for each reservoir added later. They also give the first live week something to compare with. Weeks published after the release are read from GOV.UK. Values are repeated daily between reports so charts have no gaps.

## Dashboard

Built-in cards only, one section per chosen country. England: gauge, tiles and bands for the chosen reservoirs, percent full chart. Scotland: gauge, four region tiles, chart.

## Structure

- `england.py`, `scotland.py`: fetch and parse, one file and one coordinator per country. No Home Assistant imports in the parsers.
- `map_reader.py`: image to values. No Home Assistant imports.
- `digits.json`: digit samples.
- The rest follows the gas integration.

Uses Pillow and numpy. Both are in the HA container (2026.12.3: Pillow 13.0.0, numpy 2.3.2). numpy is not a core requirement, so `manifest.json` lists it, unpinned, and Home Assistant installs it where it is missing.

Tests: all 23 maps as fixtures, plus a moved layout, a wrong colour, an unreadable digit and a missing England total.

## Open risks

| Risk | Handling |
|---|---|
| The report address contains "2026", so it will probably change in January. The previous one was "july-2025-to-march-2026", so it cannot be guessed | The series is found through the GOV.UK collection, which lists both. Check when the first 2027 report appears |
| Reports may end when the drought does. In winter 2025 to 2026 they came up to five weeks apart | The repair notice waits 42 days. The monthly EA report is a possible later source |
| No weekly map so far shows 100%, or a single digit | 100 is supported but proven only on the monthly map. A single digit stays unread and keeps the last value |
| Scottish Water refuses automated requests (checked 24 December 2026: 403 to Home Assistant's own client, for the page, `robots.txt` and documents). Its publication guide seems to allow accurate, credited copying, but this was only seen in a search result. No open dataset of the levels was found | Do not build it, and do not disguise the client. Ask Scottish Water for permission and a feed. Once it works, a page change keeps the last good week |
| The EA redraws the map or publishes a vector file again | Checks fail, last good week is kept |

## Suggested reservoirs

Since v0.1.1, setup pre-selects reservoirs from the home location already stored in Home Assistant. The lookup is local, so the location never leaves the house.

- Boundaries: Environment Agency "Water Resource Zones", simplified. Licence checked 24 December 2026: Open Government Licence, no usage restrictions, credit required. The guide says it is not meant for property-level lookups, so a suggestion is for an area, never an address. `lab/build_zones.py` simplifies them to 250 m, which moves under 1% of land points to another zone.
- Table: `docs/zone_reservoirs.csv`, with a source for each row. `stated` rows ship as suggestions. `none` rows ship so that setup can say there is no reservoir on the map for the area. `inferred` rows are held back. Zones not listed are mostly in Wales or not for drinking water.
- Rule: suggest a reservoir when the company names it as one of the zone's sources, not when it only tops up a supply that is mainly groundwater.
- Worded as "Suggested for your area", never "your reservoir": supplies are blended, and some areas use mostly groundwater. No match means no suggestion, and setup says why.

## Not in version 1

Wales beyond the four on the England map, Northern Ireland, and daily London data.

## Licence

England: Environment Agency data under the Open Government Licence v3.0. Scotland: terms to be confirmed. Credit each source in its entities' attribution and in the README.
