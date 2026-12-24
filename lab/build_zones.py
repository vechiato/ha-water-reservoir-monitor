"""Build zones.json, the simplified boundaries used to suggest reservoirs. Run from the repository root:

uv run --no-project --with shapely --with pyproj python lab/build_zones.py Water_Resource_Zones.geojson.zip

The zip is the GeoJSON download at https://www.data.gov.uk/dataset/water-resource-zones168
"""

import csv
import json
from pathlib import Path
import sys
import zipfile

from pyproj import Transformer
import shapely

TOLERANCE = 250  # metres; under 1% of land points move to another zone

with open("docs/zone_reservoirs.csv", encoding="utf-8") as f:
    wanted = {
        r["zone"]: [name for name in r["reservoirs"].split("|") if name]
        for r in csv.DictReader(f)
        if r["evidence"] in ("stated", "none")
    }
with zipfile.ZipFile(sys.argv[1]) as z:
    features = json.loads(z.read(next(n for n in z.namelist() if n.endswith("json"))))["features"]

to_wgs84 = Transformer.from_crs(27700, 4326, always_xy=True).transform
zones: dict[str, dict] = {}
for feature in features:
    code = feature["properties"]["rzcode"].strip()
    if code not in wanted:
        continue
    zone = zones.setdefault(code, {"reservoirs": wanted[code], "rings": []})
    for polygon in shapely.get_parts(shapely.geometry.shape(feature["geometry"]).simplify(TOLERANCE)):
        for ring in (polygon.exterior, *polygon.interiors):
            zone["rings"].append([[round(v, 3) for v in to_wgs84(*point[:2])] for point in ring.coords])
if missing := set(wanted) - set(zones):
    sys.exit(f"Not in the download: {missing}")
out = Path("custom_components/uk_water_reservoir_monitor/zones.json")
out.write_text(json.dumps(dict(sorted(zones.items())), separators=(",", ":")) + "\n", encoding="utf-8")
print(len(zones), "zones,", out.stat().st_size // 1024, "KB")
