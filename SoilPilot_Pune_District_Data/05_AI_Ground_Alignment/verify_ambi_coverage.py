"""Full completeness, MultiPolygon, area, owner, and visual village-footprint audit for Ambi Budruk AI KML."""

import hashlib
import json
import os
import sqlite3
import sys
import xml.etree.ElementTree as ET
from collections import Counter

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
UPLOADED_KML = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795677626385_268b944a.kml"
ORIG_GEOJSON = r"C:\Users\Admin\Desktop\gat data\Pune_District_Gat_Data\Baramati\Ambi_Budruk\Gat_Boundaries.geojson"
ORIG_KML = r"C:\Users\Admin\Desktop\gat data\kml of baramati\Ambi_Budruk.kml"


def to_utm_poly(lonlat_ext, lonlat_ints=None):
    xs, ys = TO_UTM43N.transform([p[0] for p in lonlat_ext], [p[1] for p in lonlat_ext])
    ext = list(zip(xs, ys))
    ints = []
    for ring in lonlat_ints or []:
        ix, iy = TO_UTM43N.transform([p[0] for p in ring], [p[1] for p in ring])
        ints.append(list(zip(ix, iy)))
    p = Polygon(ext, ints)
    return p if p.is_valid else make_valid(p)


def parse_kml_placemarks(kml_path):
    root = ET.parse(kml_path).getroot()
    ns = {"kml": "http://www.opengis.net/kml/2.2"}
    out = []
    for pm in root.findall(".//kml:Placemark", ns):
        name_el = pm.find("kml:name", ns)
        gat = name_el.text.strip() if name_el is not None and name_el.text else ""
        desc_el = pm.find("kml:description", ns)
        desc = desc_el.text or "" if desc_el is not None else ""
        polys = []
        for poly_el in pm.findall(".//kml:Polygon", ns):
            ext_el = poly_el.find(".//kml:outerBoundaryIs//kml:coordinates", ns)
            if ext_el is None or not ext_el.text:
                continue
            ext = [(float(t.split(",")[0]), float(t.split(",")[1])) for t in ext_el.text.strip().split() if len(t.split(",")) >= 2]
            ints = []
            for in_el in poly_el.findall(".//kml:innerBoundaryIs//kml:coordinates", ns):
                if in_el.text:
                    pts = [(float(t.split(",")[0]), float(t.split(",")[1])) for t in in_el.text.strip().split() if len(t.split(",")) >= 2]
                    if len(pts) >= 4:
                        ints.append(pts)
            polys.append((ext, ints))
        out.append({"gat": gat, "desc": desc, "polys": polys})
    return out


def main():
    print("=" * 72)
    print("AMBI BUDRUK BHUNAKSHA COMPLETENESS & COVERAGE VERIFICATION")
    print("=" * 72)

    if os.path.exists(UPLOADED_KML):
        h1 = hashlib.md5(open(AI_KML, "rb").read()).hexdigest()
        h2 = hashlib.md5(open(UPLOADED_KML, "rb").read()).hexdigest()
        print(f"Uploaded KML identical to AI test KML?: {h1 == h2}")

    # 1. SQLite BhuNaksha Raw Inspection
    conn = sqlite3.connect(DEFAULT_DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT f.field_id, f.gat_no, f.geometry_wkt_wgs84, f.area_sqm, f.recorded_area_ha,
               (SELECT COUNT(*) FROM field_owners o WHERE o.field_id = f.field_id) as owner_cnt
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        WHERE v.village_code = ?
        ORDER BY CAST(f.gat_no AS INTEGER), f.gat_no
        """,
        (AMBI_CODE,),
    )
    db_rows = cur.fetchall()
    conn.close()

    raw_geoms = {}
    multipoly_details = []
    hole_gats_raw = []
    null_wkt = []
    db_total_owners = 0

    for fid, gat, wkt_str, area_sqm, rec_ha, owner_cnt in db_rows:
        db_total_owners += owner_cnt
        gat_s = str(gat).strip()
        if not wkt_str:
            null_wkt.append(gat_s)
            continue
        g = shapely_wkt.loads(wkt_str)
        parts = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
        n_parts = len(parts)
        if n_parts > 1:
            part_areas = [round(to_utm_poly(list(sg.exterior.coords)).area, 1) for sg in parts]
            multipoly_details.append((gat_s, n_parts, part_areas))
        raw_utm = unary_union([to_utm_poly(list(sg.exterior.coords), [list(i.coords) for i in sg.interiors]) for sg in parts])
        for sg in parts:
            if len(sg.interiors) > 0:
                hole_gats_raw.append((gat_s, len(sg.interiors)))
        raw_geoms[gat_s] = {"wkt_geom": g, "utm": raw_utm, "owner_cnt": owner_cnt}

    print(f"SQLite BhuNaksha total field rows: {len(db_rows)} | NULL WKT: {len(null_wkt)}")
    print(f"SQLite MultiPolygons with >1 disconnected part: {len(multipoly_details)}")
    if multipoly_details:
        print("  MultiPolygon part areas (m2):", multipoly_details[:15])
    print(f"SQLite Polygons with interior holes: {len(hole_gats_raw)} -> {hole_gats_raw[:10]}")
    print(f"SQLite Total 7/12 owner links: {db_total_owners}")

    # 2. Check original GeoJSON / KML on disk too
    if os.path.exists(ORIG_GEOJSON):
        gj = json.load(open(ORIG_GEOJSON, encoding="utf-8"))
        gj_gats = [str(ft["properties"].get("gat_no") or ft["properties"].get("GAT_NO") or ft["properties"].get("name") or "").strip() for ft in gj.get("features", [])]
        print(f"Original BhuNaksha GeoJSON features: {len(gj.get('features', []))} (missing in DB: {len(set(gj_gats) - set(raw_geoms.keys()))})")

    if os.path.exists(ORIG_KML):
        orig_pms = parse_kml_placemarks(ORIG_KML)
        orig_gats = [p["gat"] for p in orig_pms]
        print(f"Original kml of baramati/Ambi_Budruk.kml placemarks: {len(orig_pms)} (diff vs DB: {set(orig_gats) ^ set(raw_geoms.keys())})")

    # 3. Inspect AI KML
    ai_pms = parse_kml_placemarks(AI_KML)
    ai_geoms = {}
    ai_holes = 0
    ai_owners_in_desc = 0
    for p in ai_pms:
        gat_s = p["gat"]
        u_polys = []
        for ext, ints in p["polys"]:
            ai_holes += len(ints)
            u_polys.append(to_utm_poly(ext, ints))
        ai_geoms[gat_s] = unary_union(u_polys)
        # Count bullets in 7/12 block
        ai_owners_in_desc += p["desc"].count("• ")

    db_keys = set(raw_geoms.keys())
    ai_keys = set(ai_geoms.keys())
    print(f"\nAI KML total placemarks: {len(ai_pms)} (unique Gats: {len(ai_keys)})")
    print(f"Missing Gats in AI KML vs BhuNaksha DB: {sorted(db_keys - ai_keys)}")
    print(f"Extra Gats in AI KML vs BhuNaksha DB: {sorted(ai_keys - db_keys)}")
    print(f"Gat number duplicate counts in DB: {[(k,v) for k,v in Counter([str(r[1]).strip() for r in db_rows]).items() if v>1]}")
    print(f"Interior holes preserved in AI KML: {ai_holes}")
    print(f"7/12 holder bullets preserved in AI KML descriptions: {ai_owners_in_desc} / {db_total_owners}")

    # 4. Area & Footprint Coverage Comparison (UTM Zone 43N)
    raw_union = unary_union([v["utm"] for v in raw_geoms.values()])
    ai_union = unary_union(list(ai_geoms.values()))
    raw_sum_area = sum(v["utm"].area for v in raw_geoms.values())
    ai_sum_area = sum(p.area for p in ai_geoms.values())

    print(f"\n--- VILLAGE FOOTPRINT & AREA COVERAGE (EPSG:32643 UTM 43N) ---")
    print(f"Raw BhuNaksha Sum Area : {raw_sum_area / 10000.0:.2f} Ha (Union Footprint: {raw_union.area / 10000.0:.2f} Ha)")
    print(f"AI Aligned Sum Area    : {ai_sum_area / 10000.0:.2f} Ha (Union Footprint: {ai_union.area / 10000.0:.2f} Ha)")
    print(f"Village Footprint Diff : {(ai_union.area - raw_union.area) / raw_union.area * 100.0:+.2f}%")

    # Per-Gat area differences
    diffs = []
    for k in sorted(db_keys & ai_keys):
        ra = raw_geoms[k]["utm"].area
        aa = ai_geoms[k].area
        pct = abs(aa - ra) / ra * 100.0 if ra > 0 else 0.0
        diffs.append((pct, k, ra, aa))
    diffs.sort(reverse=True)
    within_5 = sum(1 for d in diffs if d[0] <= 5.0)
    within_10 = sum(1 for d in diffs if d[0] <= 10.0)
    within_20 = sum(1 for d in diffs if d[0] <= 20.0)
    print(f"Per-Gat Area Stability: <=5%: {within_5}/{len(diffs)}, <=10%: {within_10}/{len(diffs)}, <=20%: {within_20}/{len(diffs)}, Median Diff: {np.median([d[0] for d in diffs]):.2f}%")
    print("Top 8 Largest Per-Gat Area Changes (pct_diff, gat, raw_m2, ai_m2):")
    for row in diffs[:8]:
        print(f"  Gat {row[1]}: {row[0]:.1f}% (raw={row[2]:.1f} m2 -> ai={row[3]:.1f} m2)")

    # BBox check
    raw_lons = [p[0] for v in raw_geoms.values() for p in (list(v["wkt_geom"].exterior.coords) if v["wkt_geom"].geom_type=="Polygon" else [pt for sg in v["wkt_geom"].geoms for pt in sg.exterior.coords])]
    raw_lats = [p[1] for v in raw_geoms.values() for p in (list(v["wkt_geom"].exterior.coords) if v["wkt_geom"].geom_type=="Polygon" else [pt for sg in v["wkt_geom"].geoms for pt in sg.exterior.coords])]
    ai_lons = [pt[0] for pm in ai_pms for ext, _ in pm["polys"] for pt in ext]
    ai_lats = [pt[1] for pm in ai_pms for ext, _ in pm["polys"] for pt in ext]
    print(f"\nRaw BBox: lon=[{min(raw_lons):.5f}..{max(raw_lons):.5f}], lat=[{min(raw_lats):.5f}..{max(raw_lats):.5f}]")
    print(f"AI  BBox: lon=[{min(ai_lons):.5f}..{max(ai_lons):.5f}], lat=[{min(ai_lats):.5f}..{max(ai_lats):.5f}]")

    # 5. Render Full-Village Coverage Map (downsampled 4x for crisp overview across ALL 424 Gats)
    pad = 0.0020
    patch = download_satellite_patch(min(raw_lons) - pad, min(raw_lats) - pad, max(raw_lons) + pad, max(raw_lats) + pad, zoom=18)
    scale = 4
    ow, oh = patch.width // scale, patch.height // scale
    base_small = Image.fromarray(patch.image).resize((ow, oh), Image.Resampling.BILINEAR)

    im_raw = base_small.copy()
    dr = ImageDraw.Draw(im_raw)
    for v in raw_geoms.values():
        g = v["wkt_geom"]
        sgs = [g] if g.geom_type == "Polygon" else list(g.geoms)
        for sg in sgs:
            pts = [(patch.lonlat_to_px(x, y)[0] / scale, patch.lonlat_to_px(x, y)[1] / scale) for x, y in sg.exterior.coords]
            dr.line(pts, fill=(255, 70, 70), width=1)

    im_ai = base_small.copy()
    da = ImageDraw.Draw(im_ai)
    for pm in ai_pms:
        for ext, _ in pm["polys"]:
            pts = [(patch.lonlat_to_px(x, y)[0] / scale, patch.lonlat_to_px(x, y)[1] / scale) for x, y in ext]
            da.line(pts, fill=(255, 225, 0), width=1)

    board = Image.new("RGB", (ow * 2 + 20, oh + 50), (20, 20, 20))
    board.paste(im_raw, (0, 50))
    board.paste(im_ai, (ow + 20, 50))
    db = ImageDraw.Draw(board)
    db.text((15, 16), f"1. BhuNaksha Raw Extent ({len(db_rows)} Gats, {raw_union.area/10000:.1f} Ha)", fill=(255, 110, 110))
    db.text((ow + 35, 16), f"2. AI Ground-Aligned Full Village ({len(ai_pms)} Gats, {ai_union.area/10000:.1f} Ha)", fill=(255, 225, 0))

    art_out = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_full_village_coverage_verify.png"
    board.save(art_out)
    print(f"\nSaved full-village coverage overview image: {art_out}")


if __name__ == "__main__":
    main()
