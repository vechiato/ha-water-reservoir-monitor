# UK Water Reservoir Monitor

Reservoir levels for England in Home Assistant: how full the country's reservoirs are, how that compares with the average for the time of year, and a sensor for each reservoir you choose.

Data comes from the Environment Agency's weekly [drought report](https://www.gov.uk/government/collections/water-situation-reports-for-england). You don't need an API key. Built for HA Container. It makes no Supervisor calls.

![UK Reservoirs dashboard](https://raw.githubusercontent.com/vechiato/ha-water-reservoir-monitor/main/docs/images/dashboard.png)

## What it covers

- **England**, plus four reservoirs in Wales that supply England: Dee System, Vyrnwy, Clywedog and Elan Valley Group.
- **Not Scotland, the rest of Wales or Northern Ireland.** No source was found that is both dependable and open to automated use.

The figures are weekly. A report usually comes out two or three days after the week it covers. Reports have been less frequent in winter: up to five weeks apart in early 2026.

## Sensors

All sensors belong to one device, **England reservoirs**. The entity IDs below are what you get when the device has no area. If you assign an area during setup, Home Assistant adds its name in front.

1. **Percent full** · `sensor.england_reservoirs_percent_full` · %
   Total storage for England, as stated in the report.

2. **Vs average** · `sensor.england_reservoirs_vs_average` · pp
   The gap to the average for the time of year, in percentage points. Negative means below average.

3. **Under 50%** · `sensor.england_reservoirs_under_50` · reservoirs
   How many of the 31 reservoirs and groups on the map are less than half full.

4. **Exceptionally low** · `sensor.england_reservoirs_exceptionally_low` · reservoirs
   How many are in the lowest band for the time of year.

5. **Week ending** · `sensor.england_reservoirs_week_ending` · date
   The week of the last map that could be used.

6. **One per chosen reservoir** · for example `sensor.england_reservoirs_lower_thames_group` · %
   How full it is. Attributes: `band` (from exceptionally low to exceptionally high, for the time of year) and `change` (points since the week before, empty if that week is missing).

Every sensor except Week ending has a `week_ending` attribute: the week its value is from.

**When it updates:** the Environment Agency usually publishes on Fridays, with levels for the week ending the Tuesday before. Reports can come early, late or not at all around holidays, and in winter they can be several weeks apart. The integration checks every 12 hours and keeps the last values until a new report is out.

There is no "days of supply left" sensor. Water is not pooled nationally, so a national figure would mislead.

### Which reservoir supplies my home?

The integration can't tell you for certain, but setup suggests reservoirs for your area. It looks up your Home Assistant home location in the Environment Agency's water resource zones, then pre-selects the reservoirs that the water company's own plan links to that zone. The lookup runs on your Home Assistant, so your location is not sent anywhere.

Treat it as a starting point. Most homes get a blend from several sources, and a large zone can list reservoirs far from you. If there is no suggestion, setup says why: your area mostly uses groundwater, rivers or a reservoir that the report does not cover, or it has not been confirmed yet. Wessex Water's area has none, because its reservoirs serve only part of it. The links and their sources are in [`docs/zone_reservoirs.csv`](https://github.com/vechiato/ha-water-reservoir-monitor/blob/main/docs/zone_reservoirs.csv).

### How the values are read

The Environment Agency publishes reservoir levels as a picture of a map, not as data. The integration reads the numbers and colours from the picture, then checks them:

- If the map's layout or colours are not what is expected, or its counts disagree with the report's text, the whole map is ignored.
- If a single number is not clear, only that reservoir is skipped.

A value that can't be read safely is never guessed. The sensor keeps its last good value, and `week_ending` shows how old it is. Values also survive restarts and GOV.UK being unavailable.

If there has been no usable map for more than 42 days, Home Assistant shows a repair notice.

Known limits: the map rounds to whole numbers, a reservoir below 10% can't be read, and 100% has only been tested on an older monthly map.

## Dashboard

The integration adds a **UK Reservoirs** dashboard to the sidebar (`/uk-water-reservoirs`), with the figures for England, your chosen reservoirs and charts of the last 180 days. It uses built-in cards only and is read-only.

<img src="https://raw.githubusercontent.com/vechiato/ha-water-reservoir-monitor/main/docs/images/dashboard-phone.png" alt="UK Reservoirs dashboard on a phone" width="320">

Charts start out full: history from June 2026 (July 2026 for single reservoirs) is included and imported into long-term statistics on first setup. Weeks published since your version was released are read from GOV.UK.

## Choosing reservoirs

You pick reservoirs during setup, starting from any suggested for your area, and can change them later under **Configure**. A reservoir you add gets its history too. Removing one removes its sensor.

<img src="https://raw.githubusercontent.com/vechiato/ha-water-reservoir-monitor/main/docs/images/setup.png" alt="Configure dialog with the chosen reservoirs" width="480">

## Install

Requires Home Assistant 2025.11 or newer.

**Marketplace** (Settings → Marketplace): search for **UK Water Reservoir Monitor**, select **Install**, then **Set up**.

**HACS:** search for **UK Water Reservoir Monitor**, install it, restart Home Assistant, then add it under Settings → Devices & services.

**Not in the search results?** In Marketplace, select **Add from link** and paste `https://github.com/vechiato/ha-water-reservoir-monitor`. In HACS, open the three-dot menu, select **Custom repositories**, and add the same link as an integration.

**Manual:** copy `custom_components/uk_water_reservoir_monitor/` into your `config/custom_components/` folder, restart Home Assistant, then add **UK Water Reservoir Monitor** under Settings → Devices & services.

## Updating

Install the new version, then restart Home Assistant. If Home Assistant or you rename the integration's entities, for example by choosing an area for the device during setup, refresh the dashboard page to see them.

## Tests and linting

```sh
uv sync                       # dev tools: pytest + HA test harness, mypy, pre-commit
uv run pre-commit install     # ruff, mypy, codespell, gitleaks etc. on every commit
uv run pytest                 # 22 real maps, 26 real reports, plus setup against a test HA
uv run pre-commit run --all-files
```

CI runs the same checks on every push. `DESIGN.md` explains the choices behind the integration.

## Releasing

Bump `version` in `custom_components/uk_water_reservoir_monitor/manifest.json` and push to main. The Release workflow then publishes a GitHub release for that version, with the integration zipped as an asset for HACS.

The release notes are the body of the version-bump commit (everything after its first line). Write them for users, and make the bump the last commit in the push, because the workflow reads only the newest one.

## Development lab

Throwaway HA in Podman. The integration folder is mounted read-only, so restart the container after you change the code.

```sh
mkdir -p lab/config
podman run -d --name hass-lab -p 8124:8123 -e TZ=Europe/London \
  -v "$PWD/lab/config:/config" \
  -v "$PWD/custom_components/uk_water_reservoir_monitor:/config/custom_components/uk_water_reservoir_monitor:ro" \
  ghcr.io/home-assistant/home-assistant:stable
podman exec -i -e PW=<password> hass-lab python3 - < lab/smoke.py   # onboard, add integration, check sensors + dashboard
podman restart hass-lab                                            # after code changes
```

## Licence

The code is under the MIT licence. Reservoir data contains public sector information from the Environment Agency, licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Water resource zones: contains Environment Agency information © Environment Agency and/or database rights. Some information used in this dataset is © water companies. © Crown copyright and database rights 2025 AC0000807064. This project is not affiliated with the Environment Agency.
