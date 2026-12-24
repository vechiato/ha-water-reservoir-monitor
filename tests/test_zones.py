"""Suggested reservoirs, by home location."""

import csv
import json
from pathlib import Path

import pytest

from custom_components.uk_water_reservoir_monitor import zones
from custom_components.uk_water_reservoir_monitor.map_reader import CENTRES
from custom_components.uk_water_reservoir_monitor.zones import suggest

NORTH_WEST = ["Haweswater and Thirlmere", "Dee System", "Pennines Group", "Vyrnwy"]


@pytest.mark.parametrize(
    ("lat", "lon", "expected"),
    [
        pytest.param(51.5074, -0.1278, ["Lower Thames Group", "Lower Lee Group"], id="London"),
        pytest.param(51.7520, -1.2577, ["Farmoor"], id="Oxford"),
        pytest.param(53.4808, -2.2426, NORTH_WEST, id="Manchester"),
        pytest.param(53.4084, -2.9916, NORTH_WEST, id="Liverpool"),
        pytest.param(
            52.4862,
            -1.8904,
            ["Elan Valley Group", "Derwent Valley", "Carsington & Ogston", "Draycote"],
            id="Birmingham",
        ),
        pytest.param(53.8008, -1.5491, ["Yorkshire Supply Group"], id="Leeds"),
        pytest.param(54.9783, -1.6178, ["Kielder", "Teesdale Group"], id="Newcastle"),
        pytest.param(51.7356, 0.4685, ["Hanningfield", "Abberton"], id="Chelmsford"),
        pytest.param(51.4545, -2.5879, ["Chew Valley", "Blagdon"], id="Bristol"),
        pytest.param(50.3755, -4.1427, ["Roadford"], id="Plymouth"),
        pytest.param(50.7184, -3.5339, ["Wimbleball"], id="Exeter"),
        pytest.param(52.0406, -0.7594, ["Rutland", "Grafham"], id="Milton Keynes"),
        pytest.param(50.8543, 0.5735, ["Bewl"], id="Hastings"),
        # Groundwater, rivers or a reservoir that is not on the map.
        pytest.param(52.9548, -1.1581, [], id="Nottingham"),
        pytest.param(52.6309, 1.2974, [], id="Norwich"),
        pytest.param(52.2053, 0.1218, [], id="Cambridge"),
        pytest.param(50.8225, -0.1372, [], id="Brighton"),
        pytest.param(50.9097, -1.4044, [], id="Southampton"),
        # Inferred links are not shipped.
        pytest.param(50.2632, -5.0510, [], id="Truro"),
        # Outside the zones.
        pytest.param(55.9533, -3.1883, [], id="Edinburgh"),
        pytest.param(0, 0, [], id="no location"),
    ],
)
def test_suggest(lat: float, lon: float, expected: list[str]) -> None:
    assert suggest(lat, lon) == expected


def test_shipped_zones_match_the_sourced_table() -> None:
    table = Path(__file__).parents[1] / "docs" / "zone_reservoirs.csv"
    with table.open(encoding="utf-8") as f:
        stated = {r["zone"]: r["reservoirs"].split("|") for r in csv.DictReader(f) if r["evidence"] == "stated"}
    shipped = json.loads(Path(zones.__file__).with_name("zones.json").read_text(encoding="utf-8"))
    assert {code: z["reservoirs"] for code, z in shipped.items()} == stated
    assert {name for names in stated.values() for name in names} <= set(CENTRES)
