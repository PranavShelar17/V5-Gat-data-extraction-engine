"""
Step 2 (Full BhuNaksha Recovery):
Fetches high-resolution BhuNaksha WMS tiles (STYLES=DEFAULT neon-green borders,
STYLES=VILLAGE_MAP tan interior mask, and LAYERS=PLOT_LIST pure white text labels),
vectorizes all missing split Gats & unnumbered road/river/gaothan/farm polygons,
matches split Gat numbers via column projection + PLOT_LIST glyph verification,
and verifies ~99%+ coverage of the official BhuNaksha village map.
"""

import io
import json
import math
import os
import sqlite3
import sys

import cv2
import numpy as np
import requests
import urllib3
from PIL import Image, ImageDraw
from shapely import wkt as shapely_wkt
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

urllib3.disable_warnings()

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)
from geo_utils import DEFAULT_DB_PATH, TO_UTM43N, load_village_fields

BASE = "https://mahabhunakasha.mahabhumi.gov.in"
GIS = "RVM2513272500130317150000"
AMBI_CODE = "272500130317150000"


def fetch_wms_mosaic(
    session: requests.Session,
    bx0: float,
    by0: float,
    bx1: float,
    by1: float,
    total_w: int,
    total_h: int,
    layer: str,
    style: str,
    cache_tag: str,
) -> np.ndarray:
    """Fetches a 2x2 stitched high-res BhuNaksha WMS mosaic with local caching."""
    cache_dir = os.path.join(AI_ROOT, "data_cache", "wms")
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = os.path.join(cache_dir, f"{AMBI_CODE}_{cache_tag}_{total_w}x{total_h}.png")
    if os.path.exists(cache_path) and os.path.getsize(cache_path) > 5000:
        return np.array(Image.open(cache_path).convert("RGBA"))

    mosaic = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    nx, ny = 2, 2
    pw, ph = total_w // nx, total_h // ny
    for iy in range(ny):
        for ix in range(nx):
            x0 = bx0 + (ix / nx) * (bx1 - bx0)
            x1 = bx0 + ((ix + 1) / nx) * (bx1 - bx0)
            y1 = by1 - (iy / ny) * (by1 - by0)
            y0 = by1 - ((iy + 1) / ny) * (by1 - by0)
            w_t = pw if ix == 0 else (total_w - pw)
            h_t = ph if iy == 0 else (total_h - ph)
            params = {
                "SERVICE": "WMS",
                "VERSION": "1.1.1",
                "REQUEST": "GetMap",
                "FORMAT": "image/png",
                "TRANSPARENT": "true",
                "LAYERS": layer,
                "STYLES": style,
                "state": "27",
                "gis_code": GIS,
                "giscode": GIS,
                "overlay_codes": "",
                "SRS": "EPSG:4326",
                "BBOX": f"{x0},{y0},{x1},{y1}",
                "WIDTH": str(w_t),
                "HEIGHT": str(h_t),
            }
            resp = session.get(f"{BASE}/WMS", params=params, verify=False, timeout=30)
            if resp.status_code != 200 or "image" not in resp.headers.get("content-type", ""):
                raise RuntimeError(f"WMS fetch failed ({layer}, {style}): HTTP {resp.status_code}")
            tile = Image.open(io.BytesIO(resp.content)).convert("RGBA")
            mosaic.paste(tile, (ix * pw, iy * ph))

    mosaic.save(cache_path)
    return np.array(mosaic)


def poly_px_to_lonlat(pts_px: np.ndarray, bx0: float, by0: float, bx1: float, by1: float, w: int, h: int) -> list[tuple[float, float]]:
    out = []
    for px, py in pts_px:
        lo = bx0 + (float(px) / w) * (bx1 - bx0)
        la = by1 - (float(py) / h) * (by1 - by0)
        out.append((lo, la))
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out


def match_split_label_via_plotlist(
    comp_bbox: tuple[int, int, int, int],
    comp_mask_crop: np.ndarray,
    plotlist_white: np.ndarray,
    known_templates: list[tuple[str, np.ndarray, tuple[float, float]]],
    comp_center_lonlat: tuple[float, float],
) -> tuple[str | None, float]:
    """
    Checks whether a recovered polygon contains a crisp white label inside PLOT_LIST,
    and matches it against nearby known Gat label crops via normalized cross-correlation.
    """
    x, y, bw, bh = comp_bbox
    crop_w = plotlist_white[y : y + bh, x : x + bw] & (comp_mask_crop > 0)
    if int(crop_w.sum()) < 14:
        return None, 0.0

    # Restrict search to nearby candidate Gats (within ~0.008 deg ~ 850m)
    clon, clat = comp_center_lonlat
    best_gat, best_score = None, 0.0

    # Find connected text blob inside this polygon (dilate horizontally so multi-digit numbers stay grouped)
    text_bin = cv2.dilate(crop_w.astype(np.uint8), np.ones((3, 9), np.uint8))
    n_t, _, t_stats, _ = cv2.connectedComponentsWithStats(text_bin, connectivity=8)
    for tid in range(1, n_t):
        tx, ty, tw, th, tarea = t_stats[tid]
        if tw < 5 or th < 5 or tarea < 15:
            continue
        sub_txt = crop_w[ty : ty + th, tx : tx + tw].astype(np.float32)

        for gat_no, tmpl, (glon, glat) in known_templates:
            dist_deg = math.hypot(glon - clon, glat - clat)
            if dist_deg > 0.0045:
                continue
            th_t, tw_t = tmpl.shape
            if abs(tw_t - tw) <= max(5, int(0.30 * max(tw_t, tw))) and abs(th_t - th) <= max(5, int(0.30 * max(th_t, th))):
                resized = cv2.resize(sub_txt, (tw_t, th_t), interpolation=cv2.INTER_LINEAR)
                a = resized - resized.mean()
                b = tmpl - tmpl.mean()
                denom = float(np.sqrt((a * a).sum() * (b * b).sum())) + 1e-6
                corr = float((a * b).sum() / denom)
                # Prefer directly adjacent strip split across road/stream cleanly
                adj_score = corr - 12.0 * dist_deg
                if corr >= 0.68 and adj_score > best_score:
                    best_score = adj_score
                    best_gat = gat_no

    if best_gat is not None:
        return best_gat, best_score
    return None, best_score


def main() -> None:
    print("=" * 72)
    print("STEP 2: RECOVERING ALL MISSING SPLIT & UNNUMBERED BHUNAKSHA POLYGONS")
    print("=" * 72)

    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36", "Referer": f"{BASE}/27/index.html", "Origin": BASE})
    s.get(f"{BASE}/27/index.html", verify=False, timeout=12)

    rext = s.post(f"{BASE}/rest/MapInfo/getVVVVExtentGeoref", data={"state": "27", "giscode": GIS, "srs": "4326"}, verify=False, timeout=15).json()
    xmin, ymin, xmax, ymax = float(rext["xmin"]), float(rext["ymin"]), float(rext["xmax"]), float(rext["ymax"])
    pad = 0.0012
    bx0, by0, bx1, by1 = xmin - pad, ymin - pad, xmax + pad, ymax + pad
    W = 4000
    H = int(W * (by1 - by0) / ((bx1 - bx0) * math.cos(math.radians(0.5 * (by0 + by1)))))
    print(f"Fetching 4000x{H} BhuNaksha official WMS layers (~{3650/W:.2f} m/px)...")

    wms_def = fetch_wms_mosaic(s, bx0, by0, bx1, by1, W, H, "VILLAGE_MAP", "DEFAULT", "def")
    wms_tan = fetch_wms_mosaic(s, bx0, by0, bx1, by1, W, H, "VILLAGE_MAP", "VILLAGE_MAP", "tan")
    wms_plt = fetch_wms_mosaic(s, bx0, by0, bx1, by1, W, H, "PLOT_LIST", "", "plt")

    # 1. Pure village domain mask from VILLAGE_MAP tan + line alpha
    village_alpha = (wms_tan[:, :, 3] > 180)
    # 2. Pure neon-green border lines from STYLES=DEFAULT (zero text interference!)
    r_d, g_d, b_d, a_d = wms_def[:, :, 0], wms_def[:, :, 1], wms_def[:, :, 2], wms_def[:, :, 3]
    green_borders = (a_d > 100) & (g_d > 140) & (r_d < 130) & (b_d < 130)
    # Also ensure outer village perimeter closes cleanly
    kernel3 = np.ones((3, 3), np.uint8)
    borders_closed = cv2.dilate(green_borders.astype(np.uint8), kernel3, iterations=1) > 0

    # Pure white text mask from PLOT_LIST (bright white digits on dark navy!)
    plotlist_white = (wms_plt[:, :, 3] > 150) & (wms_plt[:, :, 0] > 200) & (wms_plt[:, :, 1] > 200) & (wms_plt[:, :, 2] > 200)

    # Interior closed parcels = inside village alpha AND NOT a border line
    interiors = (village_alpha & (~borders_closed)).astype(np.uint8)

    # Load 424 existing SQLite Gats and rasterize their coverage mask
    vname, sqlite_fields = load_village_fields(AMBI_CODE)
    sqlite_mask = np.zeros((H, W), dtype=np.uint8)
    sqlite_polys_px = []

    def lonlat_to_px_arr(pts):
        return np.array([((x - bx0) / (bx1 - bx0) * W, (by1 - y) / (by1 - by0) * H) for x, y in pts], dtype=np.float64)

    for idx, f in enumerate(sqlite_fields):
        pts_px = lonlat_to_px_arr(f["rings"][0])
        pts_i = np.rint(pts_px).astype(np.int32)
        cv2.fillPoly(sqlite_mask, [pts_i], 1)
        sqlite_polys_px.append((f, Polygon(pts_px).buffer(0)))

    # Extract digit templates for all 424 known SQLite Gats from PLOT_LIST!
    known_templates = []
    for f, p_px in sqlite_polys_px:
        x0, y0, x1, y1 = [int(v) for v in p_px.bounds]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(W, x1 + 1), min(H, y1 + 1)
        if x1 <= x0 or y1 <= y0:
            continue
        sub_mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
        ext_local = np.rint(np.array(p_px.exterior.coords) - np.array([x0, y0])).astype(np.int32)
        cv2.fillPoly(sub_mask, [ext_local], 1)
        sub_txt = (plotlist_white[y0:y1, x0:x1] & (sub_mask > 0)).astype(np.uint8)
        if int(sub_txt.sum()) >= 14:
            tb = cv2.dilate(sub_txt, np.ones((3, 9), np.uint8))
            ys_t, xs_t = np.where(tb > 0)
            if len(xs_t) > 0:
                tx0, tx1 = int(xs_t.min()), int(xs_t.max()) + 1
                ty0, ty1 = int(ys_t.min()), int(ys_t.max()) + 1
                known_templates.append((f["gat_no"], sub_txt[ty0:ty1, tx0:tx1].astype(np.float32), (f["centroid_lon"], f["centroid_lat"])))

    print(f"Extracted {len(known_templates)} known PLOT_LIST label templates for split-Gat matching.")

    # Connected components of WMS interior cells
    n_comp, labels, stats, centroids = cv2.connectedComponentsWithStats(interiors, connectivity=4)
    print(f"Total closed WMS cells found: {n_comp - 1}")

    recovered = []
    split_matched_count = 0
    unnumbered_count = 0

    for cid in range(1, n_comp):
        area_px = int(stats[cid, cv2.CC_STAT_AREA])
        if area_px < 40:  # skip < ~30 m2 corner pixel dust
            continue
        x, y, bw, bh, _ = stats[cid]
        comp_crop = (labels[y : y + bh, x : x + bw] == cid).astype(np.uint8)
        covered_px = int((comp_crop & sqlite_mask[y : y + bh, x : x + bw]).sum())
        cov_ratio = covered_px / float(area_px)

        # If < 50% covered by SQLite Gats -> missing split polygon or unnumbered road/river/gaothan/farm!
        if cov_ratio < 0.50:
            # Dilate by 1 px so adjacent polygons meet cleanly at centerline instead of leaving a 1-2px gap!
            pad_c = np.pad(comp_crop, 2, mode="constant", constant_values=0)
            pad_dil = cv2.dilate(pad_c, kernel3, iterations=1)
            cnts, _ = cv2.findContours(pad_dil, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
            if not cnts:
                continue
            # Main outer contour
            outer_cnt = max(cnts, key=cv2.contourArea)
            if len(outer_cnt) < 3:
                continue
            pts_px = outer_cnt[:, 0, :].astype(np.float64) - 2.0 + np.array([x, y])
            # Simplify raw raster staircase slightly (~1.1 px = ~0.9m) in pixel space
            poly_px = Polygon(pts_px).simplify(1.1, preserve_topology=True)
            if not poly_px.is_valid:
                poly_px = make_valid(poly_px)
                if poly_px.geom_type == "MultiPolygon":
                    poly_px = max(poly_px.geoms, key=lambda g: g.area)
            if poly_px.geom_type != "Polygon" or poly_px.area < 40.0:
                continue

            ext_ll = poly_px_to_lonlat(np.array(poly_px.exterior.coords), bx0, by0, bx1, by1, W, H)
            ints_ll = [poly_px_to_lonlat(np.array(ir.coords), bx0, by0, bx1, by1, W, H) for ir in poly_px.interiors if len(ir.coords) >= 4]

            cx_p, cy_p = centroids[cid]
            clon = bx0 + (float(cx_p) / W) * (bx1 - bx0)
            clat = by1 - (float(cy_p) / H) * (by1 - by0)

            matched_gat, match_score = match_split_label_via_plotlist(
                (x, y, bw, bh), comp_crop, plotlist_white, known_templates, (clon, clat)
            )
            if matched_gat:
                kind = "SPLIT_GAT_RECOVERED"
                split_matched_count += 1
            else:
                kind = "UNNUMBERED_WMS_PARCEL"
                unnumbered_count += 1

            # Also compute UTM area
            ux, uy = TO_UTM43N.transform([p[0] for p in ext_ll], [p[1] for p in ext_ll])
            area_sqm = float(Polygon(list(zip(ux, uy))).area)

            recovered.append(
                {
                    "kind": kind,
                    "matched_gat": matched_gat,
                    "match_score": round(match_score, 3),
                    "centroid_lon": clon,
                    "centroid_lat": clat,
                    "area_sqm": round(area_sqm, 1),
                    "rings": [ext_ll] + ints_ll,
                }
            )

    print(f"Recovered missing official WMS polygons: {len(recovered)}")
    print(f"  -> Matched Split Gats (PLOT_LIST verified): {split_matched_count}")
    print(f"  -> Unnumbered Official Parcels (Roads/Streams/River/Gaothan/Farms): {unnumbered_count}")

    # Verify total combined raw WMS coverage!
    combined_mask = sqlite_mask.copy()
    for rec in recovered:
        pts_i = np.rint(lonlat_to_px_arr(rec["rings"][0])).astype(np.int32)
        cv2.fillPoly(combined_mask, [pts_i], 1)

    tot_v = int(village_alpha.sum())
    cov_before = int((village_alpha & (sqlite_mask > 0)).sum())
    cov_after = int((village_alpha & (combined_mask > 0)).sum())
    print(f"\nOfficial Village Coverage BEFORE recovery: {100.0 * cov_before / tot_v:.2f}%")
    print(f"Official Village Coverage AFTER  recovery: {100.0 * cov_after / tot_v:.2f}%")

    # Save recovered dataset JSON for Stage 4A+4B
    out_json = os.path.join(AI_ROOT, "data_cache", "ambi_recovered_wms_polygons.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(recovered, f, ensure_ascii=False)
    print(f"Saved recovered WMS polygons: {out_json}")

    # Save crisp verification image (scale 2 -> ~2000px wide)
    scale = 2
    ow, oh = W // scale, H // scale
    bg = Image.new("RGB", (W, H), (255, 255, 255))
    bg.paste(Image.fromarray(wms_tan), (0, 0), Image.fromarray(wms_tan))
    im_vis = bg.resize((ow, oh), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(im_vis)

    for rec in recovered:
        col = (0, 140, 255) if rec["kind"] == "SPLIT_GAT_RECOVERED" else (20, 180, 70)
        pts = [(p[0] / scale, p[1] / scale) for p in lonlat_to_px_arr(rec["rings"][0])]
        draw.line(pts, fill=col, width=2)
        if rec["matched_gat"]:
            cx_s = (rec["centroid_lon"] - bx0) / (bx1 - bx0) * ow
            cy_s = (by1 - rec["centroid_lat"]) / (by1 - by0) * oh
            draw.text((cx_s - 8, cy_s - 5), rec["matched_gat"], fill=(0, 80, 220))

    for f, _ in sqlite_polys_px:
        pts = [(p[0] / scale, p[1] / scale) for p in lonlat_to_px_arr(f["rings"][0])]
        draw.line(pts, fill=(220, 40, 40), width=1)

    draw.rectangle([(12, 12), (min(ow - 12, 1450), 56)], fill=(20, 20, 20))
    draw.text(
        (22, 22),
        f"RED=424 SQLite Gats | BLUE={split_matched_count} Recovered Split Gats | GREEN={unnumbered_count} Recovered Public/Road/River/Unnumbered | Coverage: {100*cov_before/tot_v:.1f}% -> {100*cov_after/tot_v:.1f}%",
        fill=(255, 255, 255),
    )
    out_vis = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_wms_full_recovery_check.png"
    im_vis.save(out_vis)
    print(f"Saved full recovery visual check: {out_vis}")


if __name__ == "__main__":
    main()
