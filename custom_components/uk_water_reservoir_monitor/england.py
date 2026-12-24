"""Environment Agency weekly drought report for England: fetch and parse. No Home Assistant imports."""

import csv
import datetime as dt
import html
from pathlib import Path
import re

import aiohttp

API = "https://www.gov.uk/api/content"
TIMEOUT = aiohttp.ClientTimeout(total=60)
# The series is renamed when a new one starts ("July 2025 to March 2026", then "2026"), so its address
# cannot be guessed. This GOV.UK collection lists them all.
COLLECTION = "/government/collections/water-situation-reports-for-england"
SERIES_TITLE = "Dry weather and drought in England"

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_DATE = rf"(\d{{1,2}}) ({'|'.join(MONTHS)})(?: (\d{{4}}))?"
_UNITS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_WORDS = [
    *_UNITS,
    *[
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
        "twenty",
    ],
    *(f"twenty-{u}" for u in _UNITS),
    "thirty",
    "thirty-one",
]
NUMBERS = {word: n for n, word in enumerate(_WORDS, 1)}
# "Fourteen reservoirs or reservoir groups remain", "9 are now classed as having"
_COUNT = (
    rf"\b(\d+|{'|'.join(sorted(NUMBERS, key=len, reverse=True))})"
    r"(?: (?:major|reservoirs?|or|groups?|are|were|is|was|now|still|remain|remained|classed|as|having))* "
)
_PERCENT = re.compile(
    r"\b(?:(?<!compared )to|at|was|is|is now) (\d+(?:\.\d+)?)%(?! (?:below|above|of (?!(?:total )?capacity)))"
)
_GAP = re.compile(r"(\d+(?:\.\d+)?)(?:%| percentage points) (below|above) (?:the )?(?:long[- ]term )?(?:average|LTA)")
_REGION = re.compile(r"(?:north|south|east|west|central)\w*(?:[- ](?:east|west))? England", re.IGNORECASE)
# On the map because they supply England.
IN_WALES = {"Dee System", "Vyrnwy", "Clywedog", "Elan Valley Group"}
EMPTY: dict = {"map_url": None, "values": {}, "reservoirs": {}}
MAX_LAG = dt.timedelta(days=14)  # reports come out 2 or 3 days after the week they cover


def all_series(collection, since=""):
    """Addresses of the report series updated on or after `since`, oldest first."""
    series = [
        d
        for d in collection["links"].get("documents", [])
        if d["title"].startswith(SERIES_TITLE) and not d.get("withdrawn") and d["public_updated_at"] >= since
    ]
    return [d["base_path"] for d in sorted(series, key=lambda d: d["public_updated_at"])]


def newest_series(collection):
    """Address of the report series updated last, or None."""
    # shortcut: an edit to an old series after a new one starts wins until the next weekly report,
    # compare the newest report of each series if that ever happens.
    return next(reversed(all_series(collection)), None)


def all_reports(index):
    """(address, last day of the period it covers) of every report in a series, oldest first."""
    reports = []
    for a in index["details"]["attachments"]:
        m = re.search(rf"{_DATE}$", a["title"].strip())
        if a["attachment_type"] == "html" and m and m[3] and (end := _date(m.groups(), dt.date.max)):
            reports.append((a["url"], end))
    return sorted(reports, key=lambda r: r[1])


def newest_report(index):
    return next(reversed(all_reports(index)), None)


def _date(parts, latest):
    """Date from (day, month, year or None). Without a year, the last such date up to `latest`."""
    day, month, year = int(parts[0]), MONTHS.index(parts[1]) + 1, parts[2]
    try:
        d = dt.date(int(year or latest.year), month, day)
        return d if year or d <= latest else d.replace(year=d.year - 1)
    except ValueError:
        return None


def _only(values):
    """The value, if every mention agrees."""
    found = set(values)
    return found.pop() if len(found) == 1 else None


def _lines(body):
    text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(?:p|li|h\d|figure)>", "\n", body)))
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]


def _week_ending(lines, period_end):
    def dates(texts):
        return [_date(m, period_end) for t in texts for m in re.findall(rf"week ending {_DATE}", t)]

    # Some weeks have no caption, or one without a date. The text then has to name a single week.
    captions = [line for line in lines if re.match(r"Figure \d", line) and "eservoir" in line]
    week = _only(dates(captions) or dates(lines))
    return week if week and dt.timedelta(0) <= period_end - week <= MAX_LAG else None


def _count(text, what):
    return _only(int(n) if n.isdigit() else NUMBERS[n.lower()] for n in re.findall(_COUNT + what, text, re.IGNORECASE))


def parse_report(body, period_end):
    """Values stated in a report. None means not stated, or stated in ways that disagree."""
    lines = _lines(body)
    text = "\n".join(lines)
    # Sentences about storage in England as a whole. Brackets hold only abbreviations and figure numbers.
    national = [
        s
        for s in re.split(r"(?<=[^\d\s])\.\s+|\n", re.sub(r" ?\([^)]*\)", "", text))
        if re.search(r"\bstorage\b", s, re.IGNORECASE)
        and re.search(r"England|\bnational", s, re.IGNORECASE)
        and not _REGION.search(s)
    ]
    percent = _only(float(v) for s in national for v in _PERCENT.findall(s))
    return {
        "map_url": _only(
            u for u in re.findall(r'<img[^>]+src="([^"]+)"', body) if re.search(r"reservoir[^/]*$", u, re.I)
        ),
        "week_ending": _week_ending(lines, period_end),
        "england_percent": percent if percent is not None and percent <= 100 else None,
        "vs_average_points": _only(
            float(v) * (-1 if way == "below" else 1) for s in national for v, way in _GAP.findall(s)
        ),
        "under_50": _count(text, r"less than (?:50%|half)"),
        "exceptionally_low": _count(text, r"exceptionally low"),
    }


def counts_agree(reservoirs, report):
    """Whether the counts stated in the report fit the values read from the map."""
    percents = [p for p, _ in reservoirs.values()]
    if None in percents:
        return True  # cannot be checked this week
    low = sum(band == "exceptionally low" for _, band in reservoirs.values())
    # The map rounds: 49.6 is drawn as 50 but counted as under 50.
    under, up_to = sum(p < 50 for p in percents), sum(p <= 50 for p in percents)
    return (report["under_50"] is None or under <= report["under_50"] <= up_to) and (
        report["exceptionally_low"] in (None, low)
    )


async def _get(session, url):
    resp = await session.get(url, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp


async def _get_json(session, path):
    return await (await _get(session, API + path)).json()


async def _fetch_report(session, url, period_end):
    return parse_report((await _get_json(session, url))["details"]["body"], period_end)


async def fetch_newest(session):
    """The newest report, parsed. LookupError if GOV.UK no longer lists one."""
    if not (series := newest_series(await _get_json(session, COLLECTION))):
        raise LookupError("no drought report series in the GOV.UK collection")
    if not (newest := newest_report(await _get_json(session, series))):
        raise LookupError(f"no reports in {series}")
    return await _fetch_report(session, *newest)


async def fetch_after(session, week):
    """Reports for the weeks after `week`, parsed, oldest first."""
    reports = []
    for series in all_series(await _get_json(session, COLLECTION), week.isoformat()):
        for url, period_end in all_reports(await _get_json(session, series)):
            if period_end > week:
                report = await _fetch_report(session, url, period_end)
                if report["week_ending"] and report["week_ending"] > week:
                    reports.append(report)
    return sorted(reports, key=lambda r: r["week_ending"])


async def fetch_map(session, url):
    """The map as SVG text."""
    return await (await _get(session, url)).text()


def _change(old, percent, week):
    """Points since the week before, or None if that week is not known."""
    if not old:
        return None
    days = (week - dt.date.fromisoformat(old["week_ending"])).days
    if days == 0:  # the same week, corrected
        return None if old["change"] is None else old["change"] + percent - old["value"]
    return percent - old["value"] if days == 7 else None


def merge(old, report, reservoirs):
    """Last good values after a report. Every value keeps the week it is from, so it can outlive later weeks.

    `reservoirs` comes from read_map(), or is None if the map was not used. JSON-safe, as this is what gets stored.
    """
    week = report["week_ending"]
    if week is None or any(week.isoformat() < v["week_ending"] for v in old["values"].values()):
        return old
    new = {"map_url": old["map_url"], "values": {**old["values"]}, "reservoirs": {**old["reservoirs"]}}

    def value(v, **extra):
        return {"value": v, "week_ending": week.isoformat(), **extra}

    for key in ("england_percent", "vs_average_points"):
        if report[key] is not None:
            new["values"][key] = value(report[key])
    if reservoirs:
        new["map_url"] = report["map_url"]
        new["values"]["week_ending"] = value(week.isoformat())
        for name, (percent, band) in reservoirs.items():
            if percent is not None:
                change = _change(old["reservoirs"].get(name), percent, week)
                new["reservoirs"][name] = value(percent, band=band, change=change)
        percents = [p for p, _ in reservoirs.values()]
        if None not in percents:
            new["values"]["under_50"] = value(sum(p < 50 for p in percents))
            bands = [band for _, band in reservoirs.values()]
            if all(bands):  # the history has none for 21 July 2026
                new["values"]["exceptionally_low"] = value(bands.count("exceptionally low"))
    return new


def load_history():
    """[(report, reservoirs or None)] for every week shipped with the integration, oldest first."""
    here = Path(__file__).parent
    maps: dict = {}
    with (here / "reservoir_history.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            maps.setdefault(r["week_ending"], {})[r["reservoir"]] = (int(r["percent_full"]), r["band"] or None)
    with (here / "england_history.csv").open(encoding="utf-8") as f:
        return [
            (
                {"map_url": None, "week_ending": dt.date.fromisoformat(r["week_ending"])}
                | {k: float(r[k]) if r[k] else None for k in ("england_percent", "vs_average_points")},
                maps.get(r["week_ending"]),
            )
            for r in csv.DictReader(f)
        ]


def replay(history):
    """[(week, last good values)] as an install running all along would have had them."""
    states, state = [], EMPTY
    for report, reservoirs in history:
        state = merge(state, report, reservoirs)
        states.append((report["week_ending"], state))
    return states
