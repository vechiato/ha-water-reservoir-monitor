# UK Water Reservoir Monitor

Home Assistant custom integration for UK reservoir levels, one device per country. `DESIGN.md` is the agreed design. Read it first.

## Rules

- Design before code. If something in `DESIGN.md` turns out wrong, propose the change and update the file before coding around it.
- Never publish a guessed number. If a value cannot be read safely, keep the last good one with its date.
- Follow `../ha-gas-storage-monitor` for structure, tooling, tests, CI and release. Do not copy its gas logic.
- No pip packages beyond numpy, which `manifest.json` lists. No Supervisor calls. It must work on HA Container.
- Parsers have no Home Assistant imports. Image decoding runs in the executor.
- Keep countries independent: one parser and one coordinator each. No UK total.
- Documentation is concise and uses no em dashes.
- Domain: `uk_water_reservoir_monitor`. Name: UK Water Reservoir Monitor.

## What is here

- `custom_components/uk_water_reservoir_monitor/`: `map_reader.py` and `digits.json` read the England map, `england.py` parses the report.
- `tests/fixtures/reports/`: the real report bodies, named by week ending date.
- `lab/smoke.py`: reads the newest live report and map inside the lab container (`hass-lab`, port 8124).
- `tests/fixtures/maps/`: 23 weekly maps. The 21 July vector file has its drawing paths removed to save space; its text is intact.
- `tests/fixtures/maps.csv`: week ending date and format for each file.
- `custom_components/uk_water_reservoir_monitor/reservoir_history.csv`: correct values for every map. Also the history to import on first setup. 21 July has no bands.
- `custom_components/uk_water_reservoir_monitor/england_history.csv`: values from the report prose, also imported. Blank means not stated.
- `custom_components/uk_water_reservoir_monitor/zones.py`: suggests reservoirs at setup by finding the home location in `zones.json`. A list means suggested, an empty list means checked with no reservoir on the map, `None` means not known.
- `docs/zone_reservoirs.csv`: the source for `zones.json`, one row per water resource zone with its evidence. `stated` and `none` rows ship, `inferred` rows do not. Never add a link without a water company source.
- `lab/build_zones.py`: rebuilds `zones.json` from that table and the Environment Agency zone map. Do not edit `zones.json` by hand.
- Run tests with `uv run pytest`, and lint with `uv run pre-commit run --all-files`.

## Facts worth knowing

- Report index: `https://www.gov.uk/api/content/government/publications/dry-weather-and-drought-in-england-2026-summary-reports`. It returns JSON, and each report has its own JSON at the same kind of address, with the HTML in `details.body`.
- The prose varies: "Storage for England was", "total storage for England rising to", "Reservoir storage for England has fallen to". Some weeks leave the total out. The gap is described as "% below average", "% below the LTA" or "percentage points below average"; all mean percentage points.
- Map file names follow no pattern. The date comes from the map caption ("week ending ..."), or from the text when the caption has none.
- The map rounds, so 49.6 is drawn as 50. The report's count under 50% can include reservoirs drawn as 50.
- Percentages in Scotland: `https://www.scottishwater.co.uk/Your-Home/Your-Water/Managing-Water-Resources/Scotlands-Water-Resource-Levels`. Weekly. Columns: area, current, change from last week, difference from average.
