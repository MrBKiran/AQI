"""Download the map outline: Natural Earth 1:10m countries, India point of view (public domain).

Indian law expects maps of India to show the boundary as depicted by the Survey of India. Compare
this outline with the Survey of India's before publishing any map.
"""

import json

import requests
from _common import parser, setup

# Pinned release, so everyone gets the same outline.
URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
       "ne_10m_admin_0_countries_ind.geojson")

cfg = setup(parser(__doc__).parse_args())
response = requests.get(URL, timeout=120)
response.raise_for_status()
data = response.json()
data["features"] = [f for f in data["features"] if f["properties"]["ADM0_A3"] == "IND"]
if len(data["features"]) != 1:
    raise SystemExit("expected exactly one India feature")
path = cfg["paths"]["raw"] / "india.geojson"
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(data))
print(path)
