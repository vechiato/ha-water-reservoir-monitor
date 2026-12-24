"""Starting tests for the reference reader. Move them with the code."""

import csv
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent / "reference"))
import map_reader as mr  # noqa: E402

FIX = ROOT / "fixtures"
MAPS = list(csv.DictReader((FIX / "maps.csv").open()))
EXPECTED: dict = {}
for row in csv.DictReader((FIX / "reservoir_history.csv").open()):
    EXPECTED.setdefault(row["week_ending"], {})[row["reservoir"]] = (int(row["percent_full"]), row["band"])
SAMPLES = mr.load_samples()


@pytest.mark.parametrize("m", [m for m in MAPS if m["format"] == "png"], ids=lambda m: m["week_ending"])
def test_reads_every_week(m):
    assert mr.read_map((FIX / "maps" / m["file"]).read_text(), SAMPLES) == EXPECTED[m["week_ending"]]


def test_vector_map_is_rejected():
    m = next(m for m in MAPS if m["format"] == "vector")
    with pytest.raises(mr.LayoutError):
        mr.read_map((FIX / "maps" / m["file"]).read_text(), SAMPLES)


def test_moved_layout_is_rejected(monkeypatch):
    img = mr.decode((FIX / "maps" / MAPS[-1]["file"]).read_text())
    monkeypatch.setattr(mr, "decode", lambda _: mr.np.roll(img, 60, axis=1))
    with pytest.raises(mr.LayoutError):
        mr.read_map("", SAMPLES)


def test_unreadable_number_is_none_not_a_guess(monkeypatch):
    img = mr.decode((FIX / "maps" / MAPS[-1]["file"]).read_text()).copy()
    x, y = mr.CENTRES["Farmoor"]
    img[y - 4 : y + 5, x - 21 : x + 22] = img[y - 14, x]  # wipe the middle of the digits
    monkeypatch.setattr(mr, "decode", lambda _: img)
    result = mr.read_map("", SAMPLES)
    assert result["Farmoor"][0] is None
    assert result["Kielder"][0] == 87
