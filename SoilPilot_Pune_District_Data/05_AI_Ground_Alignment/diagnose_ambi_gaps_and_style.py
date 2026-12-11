"""Diagnoses missing Gat numbers, internal spatial gaps/holes, neighbor gaps, and KML style for Ambi Budruk."""

import os
import sqlite3
import sys
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw
from shapely import wkt as shapely_wkt
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)
from geo_utils import DEFAULT_DB_PATH, TO_UTM43N, download_satellite_patch

AMBI_CODE = "272500130317150000"
AI_KML = os.path.join(AI_ROOT, "outputs", "Ambi_Budruk_AI_Aligned_Test.kml")


def to_utm_poly(lonlat_pts):
    xs, ys = TO_UTM43N.transform([p[0] for p in lonlat_pts], [p[1] for p in lonlat_pts])
    p = Polygon(list(zip(xs, ys)))
    return p if p.is_valid else make_valid(p)


def main():
    print("=" * 72)
    print("DIAGNOSTIC: GAT SEQUENCE, SPATIAL GAPS & NEIGHBOR COVERAGE")
    print("=" * 72)

    # 1. Inspect Ambi Budruk DB Gat numbers + adjacent Baramati villages
    conn = sqlite3.connect(DEFAULT_DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT f.gat_no, f.geometry_wkt_wgs84, f.area_sqm
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        WHERE v.village_code = ?
        """,
        (AMBI_CODE,),
    )
    ambi_rows = cur.fetchall()

    # Numeric Gat sequence check
    numeric_gats = sorted({int(str(r[0]).strip()) for r in ambi_rows if str(r[0]).strip().isdigit()})
    non_numeric = [str(r[0]).strip() for r in ambi_rows if not str(r[0]).strip().isdigit()]
    full_range = set(range(1, max(numeric_gats) + 1))
    missing_seq = sorted(full_range - set(numeric_gats))
    print(f"Ambi DB rows: {len(ambi_rows)} | Numeric Gats: {len(numeric_gats)} (1..{max(numeric_gats)}) | Non-numeric: {non_numeric}")
    print(f"Missing numbers in 1..{max(numeric_gats)} sequence ({len(missing_seq)}): {missing_seq}")

    # Check Ambi Budruk BBox and nearby villages in Baramati DB
    raw_utms = []
    raw_lons, raw_lats = [], []
    for gat, wkt_s, _ in ambi_rows:
        g = shapely_wkt.loads(wkt_s)
        parts = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
        for sg in parts:
            pts = list(sg.exterior.coords)
            raw_utms.append(to_utm_poly(pts))
            for x, y in pts:
                raw_lons.append(x)
                raw_lats.append(y)

    # Load all other Baramati villages within nearby bbox to show neighbor boundaries
    min_lon, max_lon = min(raw_lons) - 0.004, max(raw_lons) + 0.004
    min_lat, max_lat = min(raw_lats) - 0.004, max(raw_lats) + 0.004
    cur.execute(
        """
        SELECT v.village_name, v.village_code, f.gat_no, f.geometry_wkt_wgs84
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        JOIN talukas t ON v.taluka_id = t.taluka_id
        WHERE t.taluka_code = '13' AND v.village_code != ?
          AND f.centroid_lon BETWEEN ? AND ?
          AND f.centroid_lat BETWEEN ? AND ?
        """,
        (AMBI_CODE, min_lon, max_lon, min_lat, max_lat),
    )
    nbr_rows = cur.fetchall()
    conn.close()
    print(f"Nearby Baramati neighbor Gats inside expanded box: {len(nbr_rows)} across {sorted({r[0] for r in nbr_rows})}")

    # 2. Internal gaps (holes inside union) in Raw vs AI
    raw_union = unary_union(raw_utms)
    raw_polys_list = list(raw_union.geoms) if raw_union.geom_type == "MultiPolygon" else [raw_union]
    raw_holes = [(round(Polygon(h).area / 10000.0, 3), Polygon(h).centroid) for p in raw_polys_list for h in p.interiors if Polygon(h).area > 200.0]

    root = ET.parse(AI_KML).getroot()
    ns = {"kml": "http://www.opengis.net/kml/2.2"}
    ai_utms = []
    ai_ext_lonlat = []
    for pm in root.findall(".//kml:Placemark", ns):
        for cel in pm.findall(".//kml:outerBoundaryIs//kml:coordinates", ns):
            pts = [(float(t.split(",")[0]), float(t.split(",")[1])) for t in cel.text.strip().split() if len(t.split(",")) >= 2]
            ai_ext_lonlat.append(pts)
            ai_utms.append(to_utm_poly(pts))

    ai_union = unary_union(ai_utms)
    ai_polys_list = list(ai_union.geoms) if ai_union.geom_type == "MultiPolygon" else [ai_union]
    ai_holes = [(round(Polygon(h).area / 10000.0, 3), Polygon(h).centroid) for p in ai_polys_list for h in p.interiors if Polygon(h).area > 200.0]

    print(f"\nConnected outer components: Raw={len(raw_polys_list)}, AI={len(ai_polys_list)}")
    print(f"Internal gaps (>200 m2) inside Raw union : {len(raw_holes)} (total {sum(x[0] for x in raw_holes):.2f} Ha)")
    for ha, c in sorted(raw_holes, reverse=True)[:8]:
        print(f"  Raw hole: {ha:.3f} Ha at UTM ({c.x:.0f}, {c.y:.0f})")
    print(f"Internal gaps (>200 m2) inside AI  union : {len(ai_holes)} (total {sum(x[0] for x in ai_holes):.2f} Ha)")
    for ha, c in sorted(ai_holes, reverse=True)[:8]:
        print(f"  AI  hole: {ha:.3f} Ha at UTM ({c.x:.0f}, {c.y:.0f})")

    # Compute raw vs AI area NOT covered by each other (shifted zones / boundary differences)
    only_raw_ha = raw_union.difference(ai_union).area / 10000.0
    only_ai_ha = ai_union.difference(raw_union).area / 10000.0
    print(f"Shifted difference: Raw-not-in-AI = {only_raw_ha:.2f} Ha, AI-not-in-Raw = {only_ai_ha:.2f} Ha")

    # 3. Check if non-Baramati (Purandar / Daund / neighboring taluka) or un-extracted Gats border Ambi Budruk!
    # Look at our diagnostic map with AI yellow polygons + neighbor Baramati polygons in CYAN + internal holes highlighted in RED!
    patch = download_satellite_patch(min_lon, min_lat, max_lon, max_lat, zoom=18)
    scale = 4
    ow, oh = patch.width // scale, patch.height // scale
    im = Image.fromarray(patch.image).resize((ow, oh), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(im)

    # Neighbor Baramati villages in Cyan
    for vname, vcode, ngat, nwkt in nbr_rows:
        g = shapely_wkt.loads(nwkt)
        for sg in (list(g.geoms) if g.geom_type == "MultiPolygon" else [g]):
            pts = [(patch.lonlat_to_px(x, y)[0] / scale, patch.lonlat_to_px(x, y)[1] / scale) for x, y in sg.exterior.coords]
            draw.line(pts, fill=(0, 220, 255), width=1)

    # AI Ambi Budruk in Bright Yellow
    for pts_ll in ai_ext_lonlat:
        pts = [(patch.lonlat_to_px(x, y)[0] / scale, patch.lonlat_to_px(x, y)[1] / scale) for x, y in pts_ll]
        draw.line(pts, fill=(255, 225, 0), width=1)

    # Highlight internal holes (> 200m2) in Magenta/Red
    from geo_utils import FROM_UTM43N
    for p in ai_polys_list:
        for h in p.interiors:
            hp = Polygon(h)
            if hp.area > 200.0:
                xs, ys = hp.exterior.xy
                lons, lats = FROM_UTM43N.transform(list(xs), list(ys))
                pts = [(patch.lonlat_to_px(x, y)[0] / scale, patch.lonlat_to_px(x, y)[1] / scale) for x, y in zip(lons, lats)]
                draw.line(pts, fill=(255, 40, 120), width=2)

    draw.rectangle([(10, 10), (min(ow - 10, 950), 65)], fill=(0, 0, 0))
    draw.text((20, 16), f"Ambi Budruk (YELLOW, 424 Gats) vs Neighbor Villages in DB (CYAN) | Internal Gaps (PINK)", fill=(255, 255, 255))
    draw.text((20, 38), f"Missing seq numbers in BhuNaksha (1..{max(numeric_gats)}): {len(missing_seq)} | Unmapped areas outside = other villages / Purandar border", fill=(255, 210, 80))

    out_diag = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_gap_and_neighbor_diag.png"
    im.save(out_diag)
    print(f"Saved diagnostic image: {out_diag}")


if __name__ == "__main__":
    main()
