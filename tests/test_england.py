"""Report parser tests. No Home Assistant needed."""

import csv
import datetime as dt
import json
from pathlib import Path

import pytest

from custom_components.uk_water_reservoir_monitor import england
from custom_components.uk_water_reservoir_monitor.england import (
    EMPTY,
    counts_agree,
    merge,
    newest_report,
    newest_series,
    parse_report,
)

FIX = Path(__file__).parent / "fixtures"
DATA = Path(england.__file__).parent
STATED = list(csv.DictReader((DATA / "england_history.csv").open()))
HISTORY: dict = {}
for row in csv.DictReader((DATA / "reservoir_history.csv").open()):
    HISTORY.setdefault(row["week_ending"], {})[row["reservoir"]] = (int(row["percent_full"]), row["band"])
MAPS = {m["week_ending"]: m["file"] for m in csv.DictReader((FIX / "maps.csv").open())}
SERIES = "/government/publications/dry-weather-and-drought-in-england-2026-summary-reports"
END = dt.date(2026, 12, 24)


def _parse(week: str) -> dict:
    # Reports cover a period ending 2 or 3 days after the week.
    return parse_report((FIX / "reports" / f"{week}.html").read_text(), dt.date.fromisoformat(week) + dt.timedelta(2))


def _storage(sentence: str) -> dict:
    return parse_report(f"<p>{sentence}</p>", END)


@pytest.mark.parametrize("row", STATED, ids=lambda r: r["week_ending"])
def test_every_report(row: dict) -> None:
    r = _parse(row["week_ending"])
    assert r["week_ending"] == dt.date.fromisoformat(row["week_ending"])
    for key in ("england_percent", "vs_average_points", "under_50", "exceptionally_low"):
        assert r[key] == (float(row[key]) if row[key] else None), key
    file = MAPS.get(row["week_ending"])
    assert (r["map_url"] or "").rpartition("/")[2] == (file or "")


@pytest.mark.parametrize("week", [w for w in HISTORY if w != "2026-07-21"])  # that week has no bands
def test_counts_agree_with_map(week: str) -> None:
    report = _parse(week)
    assert counts_agree(HISTORY[week], report)
    assert not counts_agree(HISTORY[week], report | {"exceptionally_low": report["exceptionally_low"] + 1})
    assert not counts_agree(HISTORY[week], report | {"under_50": 31})


def test_counts_are_skipped_when_a_reservoir_is_unread() -> None:
    reservoirs = HISTORY["2026-12-22"] | {"Farmoor": (None, "notably high")}
    assert counts_agree(reservoirs, _parse("2026-12-22") | {"under_50": 31})


def test_newest_report() -> None:
    index = json.loads((FIX / "report_index.json").read_text())
    index["details"]["attachments"].reverse()  # found by date, not position
    url, end = newest_report(index)
    assert url == f"{SERIES}/dry-weather-and-drought-in-england-18-to-24-december-2026"
    assert end == END
    assert newest_report({"details": {"attachments": []}}) is None


def test_newest_series() -> None:
    collection = json.loads((FIX / "collection.json").read_text())
    assert newest_series(collection) == SERIES
    collection["links"]["documents"].append(
        {
            "title": "Dry weather and drought in England 2027: summary reports",
            "base_path": "/new",
            "public_updated_at": "2027-01-08T09:00:00Z",
        }
    )
    assert newest_series(collection) == "/new"
    assert newest_series({"links": {}}) is None


def test_week_ending_across_new_year() -> None:
    body = "<p>In the week ending 29 December, storage rose.</p>"
    assert parse_report(body, dt.date(2027, 1, 1))["week_ending"] == dt.date(2026, 12, 29)


@pytest.mark.parametrize(
    "body",
    [
        "<p>It rained.</p>",
        "<p>Up in the week ending 22 December, after the week ending 15 December.</p>",  # which one?
        "<p>Figure 2: Reservoir stocks for week ending 22 December 2025</p>",  # wrong year
        "<p>Rain in the week ending 31 February.</p>",
    ],
)
def test_unclear_week_is_none(body: str) -> None:
    assert parse_report(body, END)["week_ending"] is None


def test_disagreeing_values_are_none() -> None:
    r = _storage("Storage for England was 70%, 5% below average. Storage for England was 71%, 6% below average.")
    assert r["england_percent"] is None
    assert r["vs_average_points"] is None


@pytest.mark.parametrize(
    "sentence",
    [
        "Storage in south-east England was 40%, which is 9% below average.",
        "Storage for England fell 3.2%, compared to 3.5% last week.",
        "Storage for England increased at 84% of reservoirs.",
    ],
)
def test_other_figures_are_not_the_england_total(sentence: str) -> None:
    r = _storage(sentence)
    assert r["england_percent"] is None
    assert r["vs_average_points"] is None


def test_above_average() -> None:
    assert _storage("Storage for England was 95%, 4.5 percentage points above average.")["vs_average_points"] == 4.5


def test_count_in_words_after_a_fraction() -> None:
    r = _storage("Three-quarters of reservoirs are low, and twenty-one reservoirs are less than half full.")
    assert r["under_50"] == 21


def test_merge_every_week() -> None:
    """Week by week through all reports, as a running install would see them."""
    data = EMPTY
    for week, reservoirs in HISTORY.items():
        if week != "2026-07-21":
            data = merge(data, _parse(week), reservoirs)
    assert data["values"]["week_ending"]["value"] == "2026-12-22"
    assert data["reservoirs"]["Farmoor"] == {
        "value": 98,
        "week_ending": "2026-12-22",
        "band": "notably high",
        "change": 98 - HISTORY["2026-12-15"]["Farmoor"][0],
    }


def test_merge_keeps_what_a_week_leaves_out() -> None:
    data = merge(EMPTY, _parse("2026-11-24"), HISTORY["2026-11-24"])
    data = merge(data, _parse("2026-12-01"), HISTORY["2026-12-01"])  # no England total that week
    assert data["values"]["england_percent"] == {"value": 60.2, "week_ending": "2026-11-24"}
    assert data["values"]["week_ending"]["value"] == "2026-12-01"
    assert merge(data, _parse("2026-11-24"), HISTORY["2026-11-24"]) is data  # never goes back


def test_change_needs_the_week_before() -> None:
    first = merge(EMPTY, _parse("2026-12-01"), HISTORY["2026-12-01"])
    skipped = merge(first, _parse("2026-12-15"), HISTORY["2026-12-15"])
    assert skipped["reservoirs"]["Farmoor"]["change"] is None
    second = merge(first, _parse("2026-12-08"), HISTORY["2026-12-08"])
    corrected = merge(second, _parse("2026-12-08"), HISTORY["2026-12-08"] | {"Farmoor": (50, "normal")})
    assert corrected["reservoirs"]["Farmoor"]["change"] == 50 - HISTORY["2026-12-01"]["Farmoor"][0]
