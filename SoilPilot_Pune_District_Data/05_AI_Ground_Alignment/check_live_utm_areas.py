"""Checks actual UTM geometry area & bounds of live getPlotInfo(268/D, 289, 202) vs their printed official area & WMS boxes."""

import requests, urllib3
from shapely import wkt as shapely_wkt
from shapely.geometry import Polygon

urllib3.disable_warnings()
BASE = "https://mahabhunakasha.mahabhumi.gov.in"
GIS = "RVM2513272500130317150000"

s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0", "Referer": f"{BASE}/27/index.html", "Origin": BASE})
s.get(f"{BASE}/27/index.html", verify=False, timeout=12)

for pno in ["268/D", "270", "277", "289", "294", "298", "202", "205", "206"]:
    r = s.post(f"{BASE}/rest/MapInfo/getPlotInfo", data={"state": "27", "giscode": GIS, "plotno": pno, "srs": ""}, verify=False, timeout=12).json()
    g = shapely_wkt.loads(r["the_geom"])
    print(f"Gat {pno:<6} (UTM): plotid={r['plotid']} | geom_area={g.area:.1f} vs r['area']={r['area']} | parts={len(g.geoms) if g.geom_type=='MultiPolygon' else 1} | y_bounds=[{g.bounds[1]:.1f}..{g.bounds[3]:.1f}] (height={g.bounds[3]-g.bounds[1]:.1f}m)")
