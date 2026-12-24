"""Map reader tests. No Home Assistant needed."""

import csv
import io
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from custom_components.uk_water_reservoir_monitor import map_reader as mr

FIX = Path(__file__).parent / "fixtures"
MAPS = list(csv.DictReader((FIX / "maps.csv").open()))
EXPECTED: dict = {}
for row in csv.DictReader((Path(mr.__file__).with_name("reservoir_history.csv")).open()):
    EXPECTED.setdefault(row["week_ending"], {})[row["reservoir"]] = (int(row["percent_full"]), row["band"])
SAMPLES = mr.load_samples()
# February 2026 monthly map, read by eye: centres in its own pixels, percent and band.
MONTHLY = {
    "Kielder": (502, 149, 93, "normal"),
    "Teesdale Group": (552, 282, 100, "exceptionally high"),
    "Derwent Valley": (592, 532, 100, "normal"),
    "Dee System": (354, 614, 100, "notably high"),
    "Vyrnwy": (368, 672, 100, "notably high"),
    "Blithfield": (571, 662, 100, "above normal"),
    "Elan Valley Group": (347, 772, 100, "above normal"),
    "Rutland": (742, 692, 97, "exceptionally high"),
    "Farmoor": (645, 890, 99, "above normal"),
    "Blagdon": (455, 980, 100, "above normal"),
    "Chew Valley": (488, 975, 100, "above normal"),
    "Bough Beech": (848, 1005, 100, "above normal"),
    "Ardingly": (818, 1041, 100, "normal"),
    "Wimbleball": (350, 1038, 100, "normal"),
    "Clatworthy": (388, 1035, 100, "normal"),
    "Roadford": (252, 1117, 100, "exceptionally high"),
    "Stithians": (116, 1220, 100, "above normal"),
}


def _svg(m: dict) -> str:
    return (FIX / "maps" / m["file"]).read_text()


@pytest.fixture
def latest() -> np.ndarray:
    return mr.decode(_svg(MAPS[-1])).copy()


@pytest.mark.parametrize("m", [m for m in MAPS if m["format"] == "png"], ids=lambda m: m["week_ending"])
def test_reads_every_week(m: dict) -> None:
    assert mr.read_map(_svg(m), SAMPLES) == EXPECTED[m["week_ending"]]


def test_vector_map_is_rejected() -> None:
    with pytest.raises(mr.LayoutError):
        mr.read_map(_svg(next(m for m in MAPS if m["format"] == "vector")), SAMPLES)


def test_moved_layout_is_rejected(monkeypatch: pytest.MonkeyPatch, latest: np.ndarray) -> None:
    monkeypatch.setattr(mr, "decode", lambda _: np.roll(latest, 60, axis=1))
    with pytest.raises(mr.LayoutError):
        mr.read_map("", SAMPLES)


def test_unknown_colour_is_rejected(monkeypatch: pytest.MonkeyPatch, latest: np.ndarray) -> None:
    latest[(latest == (56, 168, 0)).all(2)] = (57, 168, 0)
    monkeypatch.setattr(mr, "decode", lambda _: latest)
    with pytest.raises(mr.LayoutError):
        mr.read_map("", SAMPLES)


def test_unreadable_number_is_none_not_a_guess(monkeypatch: pytest.MonkeyPatch, latest: np.ndarray) -> None:
    x, y = mr.CENTRES["Farmoor"]
    latest[y - 4 : y + 5, x - 21 : x + 22] = latest[y - 14, x]  # wipe the middle of the digits
    monkeypatch.setattr(mr, "decode", lambda _: latest)
    result = mr.read_map("", SAMPLES)
    assert result["Farmoor"][0] is None
    assert result["Kielder"][0] == 87


def test_leading_zero_is_refused(monkeypatch: pytest.MonkeyPatch, latest: np.ndarray) -> None:
    monkeypatch.setattr(mr, "decode", lambda _: latest)
    monkeypatch.setattr(mr, "_digit", lambda _glyph, _samples: "0")
    assert {p for p, _ in mr.read_map("", SAMPLES).values()} == {None}


def test_reads_100(monkeypatch: pytest.MonkeyPatch) -> None:
    """No weekly map has shown 100 yet, so this uses a monthly one: same drawing, smaller, JPEG."""
    small = Image.open(io.BytesIO((FIX / "monthly_map_2026_02.jpg").read_bytes())).convert("RGB")
    scale = mr.SIZE[0] / small.width
    img = np.asarray(small.resize(mr.SIZE, Image.Resampling.LANCZOS)).astype(int)
    # Undo the JPEG noise: weekly maps have exact colours.
    for colour in [*mr.BANDS, (255, 255, 255)]:
        img[np.abs(img - colour).sum(2) < 60] = colour
    monkeypatch.setattr(mr, "decode", lambda _: img)
    monkeypatch.setattr(mr, "CENTRES", {n: (round(x * scale), round(y * scale)) for n, (x, y, *_) in MONTHLY.items()})
    result = mr.read_map("", SAMPLES)
    assert {n: band for n, (_, band) in result.items()} == {n: band for n, (*_, band) in MONTHLY.items()}
    wrong = {n: p for n, (p, _) in result.items() if p not in (None, MONTHLY[n][2])}
    assert not wrong
    read = [n for n, (p, _) in result.items() if p == 100]
    assert len(read) >= 9  # of 14: the rest are too blurred at this size and stay unread
    assert "Teesdale Group" in read  # white on black
