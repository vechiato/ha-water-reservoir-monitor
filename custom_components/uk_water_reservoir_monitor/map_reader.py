"""Environment Agency weekly reservoir map: image to values. No Home Assistant imports."""

import base64
import io
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image

SIZE = (2008, 2008)
BANDS = {
    (0, 0, 0): "exceptionally high",
    (0, 77, 168): "notably high",
    (190, 210, 255): "above normal",
    (56, 168, 0): "normal",
    (255, 255, 0): "below normal",
    (255, 170, 0): "notably low",
    (255, 0, 0): "exceptionally low",
}
# Circle centres in image pixels (x, y).
CENTRES = {
    "Kielder": (952, 220),
    "Teesdale Group": (1025, 414),
    "Haweswater and Thirlmere": (903, 493),
    "Yorkshire Supply Group": (1042, 659),
    "Pennines Group": (1010, 713),
    "Derwent Valley": (1083, 775),
    "Carsington & Ogston": (1120, 874),
    "Dee System": (739, 894),
    "Vyrnwy": (759, 976),
    "Clywedog": (723, 1061),
    "Elan Valley Group": (729, 1122),
    "Blithfield": (1051, 965),
    "Dove Group": (1184, 995),
    "Rutland": (1300, 1007),
    "Draycote": (1164, 1115),
    "Grafham": (1360, 1126),
    "Lower Lee Group": (1420, 1320),
    "Farmoor": (1160, 1294),
    "Lower Thames Group": (1330, 1388),
    "Abberton": (1594, 1258),
    "Hanningfield": (1524, 1314),
    "Blagdon": (884, 1423),
    "Chew Valley": (933, 1416),
    "Bough Beech": (1453, 1459),
    "Ardingly": (1409, 1511),
    "Bewl": (1507, 1500),
    "Wimbleball": (732, 1506),
    "Clatworthy": (787, 1503),
    "Roadford": (591, 1620),
    "Colliford": (522, 1673),
    "Stithians": (393, 1771),
}
HALF_W, HALF_H = 21, 15  # crop around a centre: covers two digits, stays inside the circle
WIDE_W, RADIUS = 27, 26  # "100" is wider than that crop: read up to just inside the circle's black rim
MAX_DISTANCE = 0.12  # mean pixel difference to the nearest sample
MIN_MARGIN = 0.02  # gap to the nearest sample of any other digit


class LayoutError(ValueError):
    """The map is not in the known layout. Discard the whole week."""


def load_samples():
    data = json.loads(Path(__file__).with_name("digits.json").read_text())
    return [(d, _norm(np.array([[c == "#" for c in row] for row in rows]))) for d, rows in data]


def _norm(glyph):
    img = Image.fromarray((glyph * 255).astype("uint8")).resize((16, 24), Image.Resampling.BILINEAR)
    return np.asarray(img) / 255.0


def decode(svg):
    """PNG inside the SVG as an RGB array."""
    found = re.findall(r'href="data:image/png;base64,([^"]+)"', svg)
    if len(found) != 1:
        raise LayoutError(f"expected 1 embedded PNG, found {len(found)}")
    img = Image.open(io.BytesIO(base64.b64decode(re.sub(r"\s", "", found[0]))))
    if img.size != SIZE:
        raise LayoutError(f"unexpected image size {img.size}")
    return np.asarray(img.convert("RGB")).astype(int)


def _crop(img, x, y, half_w):
    return img[y - HALF_H : y + HALF_H + 1, x - half_w : x + half_w + 1]


def _ink(crop, background):
    # Text is black or white. White text never sits on a crop with more pure black than pure white,
    # except on the black "exceptionally high" circle.
    white = (crop.min(2) > 250).sum()
    black = (crop.max(2) < 5).sum()
    return np.array([255] * 3 if white > black or not background.any() else [0] * 3)


def _glyphs(crop, background, ink, inside=True):
    mask = (np.abs(crop - ink).sum(2) < np.abs(crop - background).sum(2)) & inside
    out, start = [], None
    for i, on in enumerate([*mask.any(0), False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            if i - start > 3:  # narrower runs are slivers of a neighbouring circle
                g = mask[:, start:i]
                rows = np.where(g.any(1))[0]
                out.append(g[rows[0] : rows[-1] + 1])
            start = None
    return out


def _digit(glyph, samples):
    v = _norm(glyph)
    best: dict[str, float] = {}
    for d, s in samples:
        best[d] = min(best.get(d, 9.0), float(np.abs(s - v).mean()))
    (d, dist), (_, other) = sorted(best.items(), key=lambda kv: kv[1])[:2]
    return d if dist <= MAX_DISTANCE and other - dist >= MIN_MARGIN else None


def _percent(img, x, y, background, samples):
    crop = _crop(img, x, y, HALF_W)
    ink = _ink(crop, background)
    digits = [_digit(g, samples) for g in _glyphs(crop, background, ink)]
    # A leading 0 is never drawn: it would be a clipped "100".
    if len(digits) == 2 and None not in digits and digits[0] != "0":
        return int("".join(digits))
    dy, dx = np.mgrid[-HALF_H : HALF_H + 1, -WIDE_W : WIDE_W + 1]
    wide = _glyphs(_crop(img, x, y, WIDE_W), background, ink, dx**2 + dy**2 <= RADIUS**2)
    return 100 if [_digit(g, samples) for g in wide] == ["1", "0", "0"] else None


def read_map(svg, samples):
    """{name: (percent or None, band)}. None means that number could not be read safely."""
    img = decode(svg)
    result = {}
    for name, (x, y) in CENTRES.items():
        colours, counts = np.unique(_crop(img, x, y, HALF_W).reshape(-1, 3), axis=0, return_counts=True)
        background = colours[counts.argmax()]
        band = BANDS.get(tuple(background.tolist()))
        if band is None:
            raise LayoutError(f"{name}: no known band colour at {x},{y}")
        result[name] = (_percent(img, x, y, background, samples), band)
    return result
