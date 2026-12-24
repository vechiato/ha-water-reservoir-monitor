# UK Water Reservoir Monitor: design

UK reservoir levels in Home Assistant, kept separate by country and built like `ha-gas-storage-monitor`. No API key.

Build order: England first, then Scotland before the first public release. Wales and Northern Ireland follow only if a dependable source turns up.

Status: draft, 24 December 2026. No integration code yet.

## Countries

One integration, one device per country. Each country has its own source, update schedule, week ending date and checks, so a failure in one never affects another.

| Country | Source | Detail | Status |
|---|---|---|---|
| England | Environment Agency weekly report | National figure plus 31 reservoirs and groups | Tested on 23 weeks |
| Scotland | Scottish Water weekly page | National figure plus North, South, East and West. No single reservoirs | Page seen, parser not tested |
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
- Counts agree with all 12 weekly reports checked, after allowing for rounding (49.6 is drawn as 50).

## Sensors

### England

1. **England percent full** (%)
2. **England vs average** (percentage points)
3. **Reservoirs under 50%** (count, from the map)
4. **Reservoirs exceptionally low** (count, from the map)
5. **Week ending** (date)
6. **One per chosen reservoir** (%), with attributes `band`, `change` and `week_ending`

### Scotland

1. **Scotland percent full** (%)
2. **Scotland vs average** (percentage points)
3. **North, South, East and West percent full** (%), with attributes `change` and `vs_average`
4. **Week ending** (date)

There is no "days of cover" for any country. Water is not pooled nationally, so a national figure would mislead.

## Setup

1. Choose countries. Default: England.
2. If England is chosen, pick reservoirs from the list of 31. Default: Lower Thames Group and Lower Lee Group.

Both can be changed later under Configure.

## Update cycle (England)

1. Every 12 hours, get the report index from the GOV.UK content API.
2. If there is a new report, get its JSON. Take the week ending date from the map caption, not the file name, because file names vary.
3. Download the SVG whose file name contains "reservoir", decode the PNG and read it off the event loop.
4. Run the checks below, then publish.

## Checks before publishing (England)

**Whole map.** If any of these fail, keep the last good week and log a warning.

- The image is 2008 x 2008 and has 31 circles where expected (4 pixel tolerance).
- Every circle colour is an exact legend colour.
- If the report states the counts, they agree with the map. The under 50% count may fall anywhere between "below 50" and "50 or below".

**Single reservoir.** If a digit is not a close match, or not clearly closer than the next candidate, or the value is not 0 to 100, only that reservoir keeps its last value and date. The two count sensors then keep theirs too, and the count check is skipped for that week.

England figures are handled separately: if the text does not state them, they keep their last value and date. They are never calculated from the map, because the map has no capacities.

If no new week arrives for 21 days, raise a Home Assistant repair notice.

## History

Ship `reservoir_history.csv` (23 weeks x 31 reservoirs) and import it on first setup. Weeks published after the release are read from GOV.UK. Values are repeated daily between reports so charts have no gaps.

## Dashboard

Built-in cards only, one section per chosen country. England: gauge, tiles and bands for the chosen reservoirs, percent full chart. Scotland: gauge, four region tiles, chart.

## Structure

- `england.py`, `scotland.py`: fetch and parse, one file and one coordinator per country. No Home Assistant imports in the parsers.
- `map_reader.py`: image to values. No Home Assistant imports.
- `digits.json`: digit samples.
- The rest follows the gas integration.

Uses Pillow and numpy. Confirm both are present in the HA container before relying on them.

Tests: all 23 maps as fixtures, plus a moved layout, a wrong colour, an unreadable digit and a missing England total.

## Open risks

| Risk | Handling |
|---|---|
| The report address contains "2026", so it will probably change in January | Look up the new year's address, with the GOV.UK search as fallback. Check when the first 2027 report appears |
| Reports may end when the drought does | Repair notice. The monthly EA report is a possible later source |
| No map so far shows 100%, and Farmoor is at 98% | The reference reader returns no value for three digits. Add support, using a real example from an older EA map if one can be found. Until then that reservoir keeps its last value |
| Scottish Water changes its page, or its reuse terms do not allow this | Scotland keeps its last good week. Check the terms before release |
| The EA redraws the map or publishes a vector file again | Checks fail, last good week is kept |

## Not in version 1

Wales beyond the four on the England map, Northern Ireland, and daily London data.

## Licence

England: Environment Agency data under the Open Government Licence v3.0. Scotland: terms to be confirmed. Credit each source in its entities' attribution and in the README.
