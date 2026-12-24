"""Environment Agency weekly drought report for England: parse. No Home Assistant imports, so it runs standalone."""

import datetime as dt
import html
import re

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
MAX_LAG = dt.timedelta(days=14)  # reports come out 2 or 3 days after the week they cover


def newest_series(collection):
    """Address of the report series updated last, or None."""
    # shortcut: an edit to an old series after a new one starts wins until the next weekly report,
    # compare the newest report of each series if that ever happens.
    series = [
        d
        for d in collection["links"].get("documents", [])
        if d["title"].startswith(SERIES_TITLE) and not d.get("withdrawn")
    ]
    return max(series, key=lambda d: d["public_updated_at"])["base_path"] if series else None


def newest_report(index):
    """(address, last day of the period it covers) of the newest report in a series, or None."""
    reports = []
    for a in index["details"]["attachments"]:
        m = re.search(rf"{_DATE}$", a["title"].strip())
        if a["attachment_type"] == "html" and m and m[3] and (end := _date(m.groups(), dt.date.max)):
            reports.append((a["url"], end))
    return max(reports, key=lambda r: r[1], default=None)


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
