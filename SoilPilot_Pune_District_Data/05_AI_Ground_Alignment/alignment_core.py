"""
Shared, memory-safe, sparse-accelerated core engine for:
1. BhuNaksha WMS missing split/public polygon recovery
2. Coarse-to-fine Thin-Plate Spline elastic registration (with collinearity fallback)
3. Sparse-Laplacian + anti-pinch shared-topology bund snapping
4. 4-folder Google Earth see-through KML + compressed geometry checkpoint export
"""

import glob
import gzip
import io
import json
import math
import os
import sys
from collections import defaultdict
from xml.sax.saxutils import escape as xml_escape

import cv2
import numpy as np
import requests
import urllib3
from PIL import Image
from scipy import sparse
from scipy.interpolate import RBFInterpolator
from scipy.spatial import cKDTree
from shapely import contains_xy
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

urllib3.disable_warnings()

AI_ROOT = r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)
from bund_features import predict_bund_attraction_numpy
from geo_utils import FROM_UTM43N, TO_UTM43N, download_satellite_patch

BASE_URL = "https://mahabhunakasha.mahabhumi.gov.in"


def _extract_dominant_polygon(geom):
    """Safely extracts the dominant valid Polygon from Polygon, MultiPolygon, or GeometryCollection."""
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type == "Polygon":
        return geom
    polys = []
    for g in getattr(geom, "geoms", []):
        if g.geom_type == "Polygon" and not g.is_empty:
            polys.append(g)
        elif g.geom_type == "MultiPolygon":
            polys.extend([pg for pg in g.geoms if not pg.is_empty])
    return max(polys, key=lambda g: g.area) if polys else None


def build_village_roi_mask(utm_polys: list[list[np.ndarray]], patch, buffer_m: float = 190.0) -> np.ndarray:
    """Rasterizes a coarse buffered village polygon mask to skip off-village inference overhead cleanly."""
    h, w = patch.height, patch.width
    ax, ay = utm_to_px_affine_approx(patch)
    scale_ds = 8
    mw, mh = max(1, (w + scale_ds - 1) // scale_ds), max(1, (h + scale_ds - 1) // scale_ds)
    mask_ds = np.zeros((mh, mw), dtype=np.uint8)
    for rings in utm_polys:
        if not rings or len(rings[0]) < 3:
            continue
        r = rings[0]
        px = np.rint((ax[0] + ax[1] * r[:, 0] + ax[2] * r[:, 1]) / scale_ds).astype(np.int32)
        py = np.rint((ay[0] + ay[1] * r[:, 0] + ay[2] * r[:, 1]) / scale_ds).astype(np.int32)
        cv2.fillPoly(mask_ds, [np.column_stack([px, py])], 1)
    # Dilate by buffer_m (~190m covers max +/-84m global shift + +/-60m local TPS + 32px halo comfortably)
    rad_px = max(3, int(math.ceil(buffer_m / max(patch.meters_per_pixel * scale_ds, 0.5))))
    k = 2 * rad_px + 1
    mask_ds = cv2.dilate(mask_ds, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return cv2.resize(mask_ds, (w, h), interpolation=cv2.INTER_NEAREST) > 0


def utm_ring(lonlat_pts: list[tuple[float, float]]) -> np.ndarray:
    xs, ys = TO_UTM43N.transform([p[0] for p in lonlat_pts], [p[1] for p in lonlat_pts])
    return np.column_stack([xs, ys]).astype(np.float64)


def lonlat_ring(utm_pts: np.ndarray) -> list[tuple[float, float]]:
    lons, lats = FROM_UTM43N.transform(utm_pts[:, 0], utm_pts[:, 1])
    return list(zip(lons, lats))


def create_bhunaksha_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
            "Referer": f"{BASE_URL}/27/index.html",
            "Origin": BASE_URL,
        }
    )
    try:
        s.get(f"{BASE_URL}/27/index.html", verify=False, timeout=12)
    except Exception:
        pass
    return s


def _fetch_wms_mosaic(
    session: requests.Session,
    giscode: str,
    vcode: str,
    bx0: float,
    by0: float,
    bx1: float,
    by1: float,
    total_w: int,
    total_h: int,
    layer: str,
    style: str,
    cache_tag: str,
) -> np.ndarray | None:
    cache_dir = os.path.join(AI_ROOT, "data_cache", "wms")
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = os.path.join(cache_dir, f"{vcode}_{cache_tag}_{total_w}x{total_h}.png")
    if os.path.exists(cache_path) and os.path.getsize(cache_path) > 3000:
        try:
            return np.array(Image.open(cache_path).convert("RGBA"))
        except Exception:
            pass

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
                "gis_code": giscode,
                "giscode": giscode,
                "overlay_codes": "",
                "SRS": "EPSG:4326",
                "BBOX": f"{x0},{y0},{x1},{y1}",
                "WIDTH": str(w_t),
                "HEIGHT": str(h_t),
            }
            tile_im = None
            for attempt in range(3):
                try:
                    resp = session.get(f"{BASE_URL}/WMS", params=params, verify=False, timeout=25)
                    if resp.status_code == 200 and "image" in resp.headers.get("content-type", ""):
                        tile_im = Image.open(io.BytesIO(resp.content)).convert("RGBA")
                        break
                except Exception:
                    pass
            if tile_im is None:
                return None
            mosaic.paste(tile_im, (ix * pw, iy * ph))

    mosaic.save(cache_path)
    return np.array(mosaic)


def _match_split_label(
    comp_bbox: tuple[int, int, int, int],
    comp_crop: np.ndarray,
    plotlist_white: np.ndarray,
    known_templates: list[tuple[str, np.ndarray, tuple[float, float]]],
    comp_center_ll: tuple[float, float],
) -> tuple[str | None, float]:
    x, y, bw, bh = comp_bbox
    crop_w = plotlist_white[y : y + bh, x : x + bw] & (comp_crop > 0)
    if int(crop_w.sum()) < 14:
        return None, 0.0

    clon, clat = comp_center_ll
    best_gat, best_score = None, 0.0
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
                adj_score = corr - 12.0 * dist_deg
                if corr >= 0.68 and adj_score > best_score:
                    best_score = adj_score
                    best_gat = gat_no
    return best_gat, best_score


def recover_missing_wms_polygons(
    session: requests.Session,
    giscode: str,
    vcode: str,
    sqlite_fields: list[dict],
) -> tuple[list[dict], dict]:
    """Recovers all missing split Gats & unnumbered official BhuNaksha WMS parcels safely."""
    cache_json = os.path.join(AI_ROOT, "data_cache", "wms", f"{vcode}_recovered.json")
    if os.path.exists(cache_json):
        try:
            with open(cache_json, "r", encoding="utf-8") as f:
                cached = json.load(f)
            return cached["recovered"], cached["stats"]
        except Exception:
            pass

    all_lons = [p[0] for f in sqlite_fields for r in f["rings"] for p in r]
    all_lats = [p[1] for f in sqlite_fields for r in f["rings"] for p in r]
    xmin, xmax = min(all_lons), max(all_lons)
    ymin, ymax = min(all_lats), max(all_lats)

    georef_ok = False
    try:
        rext = session.post(f"{BASE_URL}/rest/MapInfo/getVVVVExtentGeoref", data={"state": "27", "giscode": giscode, "srs": "4326"}, verify=False, timeout=15)
        if rext.status_code == 200:
            ext = rext.json()
            if ext.get("xmax") and ext.get("ymax"):
                xmin = min(xmin, float(ext["xmin"]))
                ymin = min(ymin, float(ext["ymin"]))
                xmax = max(xmax, float(ext["xmax"]))
                ymax = max(ymax, float(ext["ymax"]))
                georef_ok = True
    except Exception:
        pass

    pad = 0.0012
    bx0, by0, bx1, by1 = xmin - pad, ymin - pad, xmax + pad, ymax + pad
    cos_lat = math.cos(math.radians(0.5 * (by0 + by1)))
    width_m = (bx1 - bx0) * 111320.0 * cos_lat
    height_m = (by1 - by0) * 110680.0
    # ~1.0 m/px target resolution, capped safely in [2400, 4400] for GeoServer stability
    W = int(max(2400, min(4400, round(width_m))))
    H = int(max(2400, min(4800, round(W * (by1 - by0) / ((bx1 - bx0) * cos_lat)))))

    wms_def = _fetch_wms_mosaic(session, giscode, vcode, bx0, by0, bx1, by1, W, H, "VILLAGE_MAP", "DEFAULT", "def")
    wms_tan = _fetch_wms_mosaic(session, giscode, vcode, bx0, by0, bx1, by1, W, H, "VILLAGE_MAP", "VILLAGE_MAP", "tan")
    wms_plt = _fetch_wms_mosaic(session, giscode, vcode, bx0, by0, bx1, by1, W, H, "PLOT_LIST", "", "plt")

    # Offline fallback / bbox calibration: whenever live GeoServer georef was unavailable (503), fit exact cached PNG bbox!
    if wms_def is None or wms_tan is None or wms_plt is None or not georef_ok:
        if wms_def is None or wms_tan is None or wms_plt is None:
            wms_dir = os.path.join(AI_ROOT, "data_cache", "wms")
            def_hits = sorted(glob.glob(os.path.join(wms_dir, f"{vcode}_def_*.png")))
            tan_hits = sorted(glob.glob(os.path.join(wms_dir, f"{vcode}_tan_*.png")))
            plt_hits = sorted(glob.glob(os.path.join(wms_dir, f"{vcode}_plt_*.png")))
            if def_hits and tan_hits and plt_hits:
                wms_def = np.array(Image.open(def_hits[0]).convert("RGBA"))
                wms_tan = np.array(Image.open(tan_hits[0]).convert("RGBA"))
                wms_plt = np.array(Image.open(plt_hits[0]).convert("RGBA"))
                H, W = wms_def.shape[:2]
            else:
                wms_def = None
        if wms_def is not None and wms_tan is not None and wms_plt is not None:
            if wms_tan.shape[:2] == (H, W) and wms_plt.shape[:2] == (H, W):
                from scipy.optimize import minimize
                green_f = ((wms_def[:, :, 3] > 100) & (wms_def[:, :, 1] > 140) & (wms_def[:, :, 0] < 130) & (wms_def[:, :, 2] < 130)).astype(np.float32)
                bg_m = cv2.GaussianBlur(green_f, (0, 0), sigmaX=2.5)
                bg_f = cv2.GaussianBlur(green_f, (0, 0), sigmaX=1.5)
                slon_sql = (xmax - xmin) + 2.0 * pad
                slat_sql = (ymax - ymin) + 2.0 * pad
                span_cands = [(slon_sql, slat_sql)]
                ys_t, xs_t = np.where(wms_tan[:, :, 3] > 180)
                if len(xs_t) > 0:
                    L, R = float(xs_t.min()), float(W - 1 - xs_t.max())
                    T, B = float(ys_t.min()), float(H - 1 - ys_t.max())
                    if abs(L - R) <= 10.0 and abs(T - B) <= 10.0 and min(L, R, T, B) >= 10.0:
                        span_cands.insert(0, (pad * W / (0.5 * (L + R)), pad * H / (0.5 * (T + B))))

                b_pts = np.array([(p[0], p[1]) for f in sqlite_fields for r in f["rings"] for p in r[::max(1, len(r) // 12)]])
                best_2d = (-1.0, xmin - pad, ymax + pad, slon_sql, slat_sql)
                for slon_c, slat_c in span_cands:
                    for dx_m in range(-160, 161, 6):
                        for dy_m in range(-160, 161, 6):
                            cx0 = xmin - pad + dx_m / (111320.0 * cos_lat)
                            cy1 = ymax + pad + dy_m / 110680.0
                            px = np.clip(np.rint((b_pts[:, 0] - cx0) / slon_c * W).astype(np.int32), 0, W - 1)
                            py = np.clip(np.rint((cy1 - b_pts[:, 1]) / slat_c * H).astype(np.int32), 0, H - 1)
                            sc = float(bg_m[py, px].mean())
                            if sc > best_2d[0]:
                                best_2d = (sc, cx0, cy1, slon_c, slat_c)

                _, cx0_b, cy1_b, slon_b, slat_b = best_2d
                res_2d = minimize(
                    lambda pr: -float(bg_f[np.clip(np.rint((pr[1] - b_pts[:, 1]) / slat_b * H).astype(np.int32), 0, H - 1),
                                           np.clip(np.rint((b_pts[:, 0] - pr[0]) / slon_b * W).astype(np.int32), 0, W - 1)].mean()),
                    [cx0_b, cy1_b],
                    method="Nelder-Mead",
                    options={"maxiter": 150},
                )
                bx0, by1 = float(res_2d.x[0]), float(res_2d.x[1])
                bx1, by0 = bx0 + slon_b, by1 - slat_b
            else:
                wms_def = None

    if wms_def is None or wms_tan is None or wms_plt is None:
        return [], {"wms_ok": False, "cov_before_pct": None, "cov_after_pct": None, "recovered_split": 0, "recovered_public": 0}

    village_alpha = wms_tan[:, :, 3] > 180
    r_d, g_d, b_d, a_d = wms_def[:, :, 0], wms_def[:, :, 1], wms_def[:, :, 2], wms_def[:, :, 3]
    green_borders = (a_d > 100) & (g_d > 140) & (r_d < 130) & (b_d < 130)
    kernel3 = np.ones((3, 3), np.uint8)
    borders_closed = cv2.dilate(green_borders.astype(np.uint8), kernel3, iterations=1) > 0
    plotlist_white = (wms_plt[:, :, 3] > 150) & (wms_plt[:, :, 0] > 200) & (wms_plt[:, :, 1] > 200) & (wms_plt[:, :, 2] > 200)

    interiors = (village_alpha & (~borders_closed)).astype(np.uint8)
    sqlite_mask = np.zeros((H, W), dtype=np.uint8)
    sqlite_polys_px = []

    def ll_to_px_arr(pts):
        return np.array([((x - bx0) / (bx1 - bx0) * W, (by1 - y) / (by1 - by0) * H) for x, y in pts], dtype=np.float64)

    for f in sqlite_fields:
        pts_px = ll_to_px_arr(f["rings"][0])
        cv2.fillPoly(sqlite_mask, [np.rint(pts_px).astype(np.int32)], 1)
        sqlite_polys_px.append((f, Polygon(pts_px).buffer(0)))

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
                known_templates.append((
                    f["gat_no"],
                    sub_txt[int(ys_t.min()) : int(ys_t.max()) + 1, int(xs_t.min()) : int(xs_t.max()) + 1].astype(np.float32),
                    (f["centroid_lon"], f["centroid_lat"]),
                ))

    n_comp, labels, stats_cc, centroids = cv2.connectedComponentsWithStats(interiors, connectivity=4)
    recovered = []
    split_cnt, pub_cnt = 0, 0

    for cid in range(1, n_comp):
        area_px = int(stats_cc[cid, cv2.CC_STAT_AREA])
        if area_px < 40:
            continue
        x, y, bw, bh, _ = stats_cc[cid]
        comp_crop = (labels[y : y + bh, x : x + bw] == cid).astype(np.uint8)
        cov_ratio = int((comp_crop & sqlite_mask[y : y + bh, x : x + bw]).sum()) / float(area_px)
        if cov_ratio < 0.50:
            pad_c = np.pad(comp_crop, 2, mode="constant", constant_values=0)
            pad_dil = cv2.dilate(pad_c, kernel3, iterations=1)
            cnts, hier = cv2.findContours(pad_dil, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
            if not cnts:
                continue
            outer_idx = max(range(len(cnts)), key=lambda i_c: cv2.contourArea(cnts[i_c]))
            outer_cnt = cnts[outer_idx]
            if len(outer_cnt) < 3:
                continue
            pts_px = outer_cnt[:, 0, :].astype(np.float64) - 2.0 + np.array([x, y])
            holes_px = []
            if hier is not None:
                for cidx, h_cnt in enumerate(cnts):
                    if hier[0][cidx][3] == outer_idx and len(h_cnt) >= 4 and cv2.contourArea(h_cnt) >= 25.0:
                        holes_px.append(h_cnt[:, 0, :].astype(np.float64) - 2.0 + np.array([x, y]))
            poly_px = Polygon(pts_px, holes_px if holes_px else None).simplify(1.1, preserve_topology=True)
            if not poly_px.is_valid:
                poly_px = _extract_dominant_polygon(make_valid(poly_px))
            if poly_px is None or poly_px.geom_type != "Polygon" or poly_px.area < 40.0:
                continue

            def _px2ll(arr):
                pts = [(bx0 + (float(px) / W) * (bx1 - bx0), by1 - (float(py) / H) * (by1 - by0)) for px, py in arr]
                if pts and pts[0] != pts[-1]:
                    pts.append(pts[0])
                return pts

            ext_ll = _px2ll(np.array(poly_px.exterior.coords))
            ints_ll = [_px2ll(np.array(ir.coords)) for ir in poly_px.interiors if len(ir.coords) >= 4]
            cx_p, cy_p = centroids[cid]
            clon = bx0 + (float(cx_p) / W) * (bx1 - bx0)
            clat = by1 - (float(cy_p) / H) * (by1 - by0)
            mgat, _ = _match_split_label((x, y, bw, bh), comp_crop, plotlist_white, known_templates, (clon, clat))
            if mgat:
                kind = "SPLIT_GAT_RECOVERED"
                split_cnt += 1
            else:
                kind = "UNNUMBERED_WMS_PARCEL"
                pub_cnt += 1
            recovered.append({"kind": kind, "matched_gat": mgat, "rings": [ext_ll] + ints_ll})

    combined_mask = sqlite_mask.copy()
    for rec in recovered:
        cv2.fillPoly(combined_mask, [np.rint(ll_to_px_arr(r)).astype(np.int32) for r in rec["rings"]], 1)

    tot_v = max(int(village_alpha.sum()), 1)
    stats_out = {
        "wms_ok": True,
        "cov_before_pct": round(100.0 * int((village_alpha & (sqlite_mask > 0)).sum()) / tot_v, 2),
        "cov_after_pct": round(100.0 * int((village_alpha & (combined_mask > 0)).sum()) / tot_v, 2),
        "recovered_split": split_cnt,
        "recovered_public": pub_cnt,
    }
    with open(cache_json, "w", encoding="utf-8") as f:
        json.dump({"recovered": recovered, "stats": stats_out}, f)
    return recovered, stats_out


def sample_utm_boundaries(utm_polys: list[list[np.ndarray]], spacing_m: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
    pts_list = []
    for rings in utm_polys:
        for r in rings:
            for i in range(len(r) - 1):
                p1, p2 = r[i], r[i + 1]
                d = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
                n = max(1, int(math.ceil(d / spacing_m)))
                ts = np.linspace(0.0, 1.0, n, endpoint=False)[:, None]
                pts_list.append(p1[None, :] + ts * (p2 - p1)[None, :])
    arr = np.vstack(pts_list)
    return arr[:, 0], arr[:, 1]


def utm_to_px_affine_approx(patch) -> tuple[np.ndarray, np.ndarray]:
    lons = np.linspace(patch.tl_lon, patch.br_lon, 5)
    lats = np.linspace(patch.br_lat, patch.tl_lat, 5)
    xs_u, ys_u, xs_p, ys_p = [], [], [], []
    for lo in lons:
        for la in lats:
            ex, ny = TO_UTM43N.transform(lo, la)
            px, py = patch.lonlat_to_px(lo, la)
            xs_u.append(ex)
            ys_u.append(ny)
            xs_p.append(px)
            ys_p.append(py)
    M = np.column_stack([np.ones(len(xs_u)), xs_u, ys_u])
    ax, _, _, _ = np.linalg.lstsq(M, np.array(xs_p), rcond=None)
    ay, _, _, _ = np.linalg.lstsq(M, np.array(ys_p), rcond=None)
    return ax, ay


def eval_score(field: np.ndarray, ex: np.ndarray, ny: np.ndarray, ax: np.ndarray, ay: np.ndarray) -> float:
    h, w = field.shape
    px = np.rint(ax[0] + ax[1] * ex + ax[2] * ny).astype(np.int32)
    py = np.rint(ay[0] + ay[1] * ex + ay[2] * ny).astype(np.int32)
    valid = (px >= 0) & (px < w) & (py >= 0) & (py < h)
    if not valid.any():
        return -1.0
    return float(field[py[valid], px[valid]].mean())


def stage4a_elastic_warp(
    utm_polys: list[list[np.ndarray]],
    p_blend: np.ndarray,
    patch,
    s_mid: np.ndarray | None = None,
) -> tuple[list[list[np.ndarray]], int, float, float]:
    ax, ay = utm_to_px_affine_approx(patch)
    h_img, w_img = p_blend.shape
    # Fast 4x-downsampled sigmaX=20 gaussian blur (~16x faster & lower RAM with virtually identical smoothing)
    ds_w, ds_h = max(1, w_img // 4), max(1, h_img // 4)
    p_ds = cv2.resize(p_blend, (ds_w, ds_h), interpolation=cv2.INTER_AREA)
    s_wide_ds = cv2.GaussianBlur(p_ds, (0, 0), sigmaX=5.0)
    s_wide = cv2.resize(s_wide_ds, (w_img, h_img), interpolation=cv2.INTER_LINEAR)
    if s_mid is None:
        s_mid = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=7.5)
    s_coarse = (0.55 * s_wide + 0.45 * s_mid).astype(np.float32)
    del s_wide, s_wide_ds, p_ds

    ex_all, ny_all = sample_utm_boundaries(utm_polys, spacing_m=10.0)
    # Stride cleanly for fast global scan on very large villages (>15k samples)
    step_g = max(1, len(ex_all) // 10000)
    ex_sub, ny_sub = ex_all[::step_g], ny_all[::step_g]

    best_g_score, g_dx, g_dy = -1.0, 0.0, 0.0
    for dx in range(-84, 85, 7):
        for dy in range(-84, 85, 7):
            sc = eval_score(s_coarse, ex_sub + dx, ny_sub + dy, ax, ay)
            if sc > best_g_score:
                best_g_score, g_dx, g_dy = sc, float(dx), float(dy)
    for dx in np.arange(g_dx - 8, g_dx + 8.5, 2.0):
        for dy in np.arange(g_dy - 8, g_dy + 8.5, 2.0):
            sc = eval_score(s_mid, ex_sub + dx, ny_sub + dy, ax, ay)
            if sc > best_g_score:
                best_g_score, g_dx, g_dy = sc, float(dx), float(dy)

    ex_g, ny_g = ex_all + g_dx, ny_all + g_dy
    min_e, max_e = float(ex_g.min()), float(ex_g.max())
    min_n, max_n = float(ny_g.min()), float(ny_g.max())
    grid_e = np.arange(min_e + 200, max_e - 100, 440.0)
    grid_n = np.arange(min_n + 200, max_n - 100, 440.0)

    raw_nodes = []
    for ge in grid_e:
        for gn in grid_n:
            in_win = (np.abs(ex_g - ge) <= 390.0) & (np.abs(ny_g - gn) <= 390.0)
            n_in = int(in_win.sum())
            if n_in < 70:
                continue
            we, wn = ex_g[in_win], ny_g[in_win]
            stride = max(1, n_in // 320)
            we_s, wn_s = we[::stride], wn[::stride]

            scores = []
            for dx in range(-60, 61, 5):
                for dy in range(-60, 61, 5):
                    scores.append((eval_score(s_coarse, we_s + dx, wn_s + dy, ax, ay), float(dx), float(dy)))
            scores.sort(key=lambda t: t[0], reverse=True)
            best_sc, ldx, ldy = scores[0]
            med_sc = float(np.median([t[0] for t in scores]))
            mad_sc = float(np.median([abs(t[0] - med_sc) for t in scores])) + 1e-5
            z_conf = (best_sc - med_sc) / mad_sc

            for dx in np.arange(ldx - 6, ldx + 6.5, 1.5):
                for dy in np.arange(ldy - 6, ldy + 6.5, 1.5):
                    sc = eval_score(s_mid, we_s + dx, wn_s + dy, ax, ay)
                    if sc > best_sc:
                        best_sc, ldx, ldy = sc, float(dx), float(dy)
            raw_nodes.append({"e": float(ge), "n": float(gn), "dx": ldx, "dy": ldy, "z_conf": float(z_conf)})

    accepted = []
    if raw_nodes:
        coords_n = np.array([[nd["e"], nd["n"]] for nd in raw_nodes])
        for nd in raw_nodes:
            if nd["z_conf"] < 2.2:
                continue
            dists = np.hypot(coords_n[:, 0] - nd["e"], coords_n[:, 1] - nd["n"])
            nbr_idx = np.where((dists > 10.0) & (dists <= 1150.0))[0]
            if len(nbr_idx) >= 3:
                nbr_dx = np.median([raw_nodes[j]["dx"] for j in nbr_idx])
                nbr_dy = np.median([raw_nodes[j]["dy"] for j in nbr_idx])
                if math.hypot(nd["dx"] - nbr_dx, nd["dy"] - nbr_dy) > 28.0 and nd["z_conf"] < 5.0:
                    continue
            accepted.append(nd)

    # Check non-collinearity before fitting 2D TPS (protects tiny or skinny strip villages)
    use_tps = False
    if len(accepted) >= 4:
        ctrl_xy = np.array([[nd["e"], nd["n"]] for nd in accepted])
        centered = ctrl_xy - ctrl_xy.mean(axis=0)
        _, svs, _ = np.linalg.svd(centered, full_matrices=False)
        if len(svs) == 2 and svs[1] > 180.0:
            use_tps = True

    warped_polys = []
    if use_tps:
        ctrl_dxy = np.array([[g_dx + nd["dx"], g_dy + nd["dy"]] for nd in accepted])
        rbf = RBFInterpolator(ctrl_xy, ctrl_dxy, kernel="thin_plate_spline", smoothing=1.5e7)
        for rings in utm_polys:
            warped_polys.append([r + rbf(r) for r in rings])
    else:
        shift_vec = np.array([g_dx, g_dy], dtype=np.float64)
        if accepted:
            shift_vec += np.median([[nd["dx"], nd["dy"]] for nd in accepted], axis=0)
        for rings in utm_polys:
            warped_polys.append([r + shift_vec for r in rings])

    return warped_polys, (len(accepted) if use_tps else 0), g_dx, g_dy


def stage4b_shared_topology_snap(
    warped_polys: list[list[np.ndarray]],
    p_blend: np.ndarray | None,
    patch,
    max_snap_m: float = 8.5,
    densify_m: float = 16.0,
    s_fine: np.ndarray | None = None,
    phases: list[tuple[np.ndarray, int, float, float, float]] | None = None,
    opp_ratio: float = 0.30,
    straight_snap: bool = False,
    straight_tol_m: float = 5.0,
) -> list[list[np.ndarray]]:
    ax, ay = utm_to_px_affine_approx(patch)
    h_img, w_img = patch.height, patch.width
    if phases is None:
        if s_fine is None:
            s_fine = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=2.2)
        s_med = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=5.0)
        field = (0.65 * s_fine + 0.35 * s_med).astype(np.float32)
        del s_med
        phases_eff = [(field, 15, 1.05, 0.32, 0.07), (field, 11, 0.65, 0.32, 0.07)]
    else:
        phases_eff = phases

    all_raw_pts = np.vstack([r[:-1] for rings in warped_polys for r in rings])
    tree = cKDTree(all_raw_pts)
    groups = tree.query_ball_tree(tree, r=1.4)

    n_raw = len(all_raw_pts)
    raw_to_canon = np.full(n_raw, -1, dtype=np.int32)
    canon_pts = []
    for i in range(n_raw):
        if raw_to_canon[i] != -1:
            continue
        cluster = [i]
        raw_to_canon[i] = len(canon_pts)
        for nb in groups[i]:
            if raw_to_canon[nb] == -1:
                raw_to_canon[nb] = len(canon_pts)
                cluster.append(nb)
        canon_pts.append(all_raw_pts[cluster].mean(axis=0))

    ring_node_ids = []
    offset = 0
    for rings in warped_polys:
        p_rings = []
        for r in rings:
            m = len(r) - 1
            ids = [int(raw_to_canon[offset + k]) for k in range(m)]
            offset += m
            cleaned = []
            for nid in ids:
                if not cleaned or cleaned[-1] != nid:
                    cleaned.append(nid)
            if len(cleaned) >= 2 and cleaned[0] == cleaned[-1]:
                cleaned.pop()
            if len(cleaned) >= 3:
                p_rings.append(cleaned)
        ring_node_ids.append(p_rings)

    nodes = list(canon_pts)
    edge_chains: dict[tuple[int, int], list[int]] = {}
    for p_rings in ring_node_ids:
        for r_ids in p_rings:
            k = len(r_ids)
            for idx in range(k):
                a, b = r_ids[idx], r_ids[(idx + 1) % k]
                if a == b:
                    continue
                ekey = (a, b) if a < b else (b, a)
                if ekey not in edge_chains:
                    pa, pb = nodes[ekey[0]], nodes[ekey[1]]
                    dist = float(np.hypot(pb[0] - pa[0], pb[1] - pa[1]))
                    n_sub = max(1, int(math.ceil(dist / densify_m)))
                    chain = [ekey[0]]
                    for s in range(1, n_sub):
                        chain.append(len(nodes))
                        nodes.append(pa + (s / float(n_sub)) * (pb - pa))
                    chain.append(ekey[1])
                    edge_chains[ekey] = chain

    neighbors: defaultdict[int, set[int]] = defaultdict(set)
    for p_rings in ring_node_ids:
        for r_ids in p_rings:
            d_ring = []
            k = len(r_ids)
            for idx in range(k):
                a, b = r_ids[idx], r_ids[(idx + 1) % k]
                if a == b:
                    continue
                ekey = (a, b) if a < b else (b, a)
                chain = edge_chains[ekey]
                d_ring.extend((chain if a < b else list(reversed(chain)))[:-1])
            dk = len(d_ring)
            for idx in range(dk):
                u, v = d_ring[idx], d_ring[(idx + 1) % dk]
                if u != v:
                    neighbors[u].add(v)
                    neighbors[v].add(u)

    coords = np.array(nodes, dtype=np.float64)
    orig_coords = coords.copy()
    n_nodes = len(coords)
    is_junction = np.array([len(neighbors[i]) >= 3 for i in range(n_nodes)], dtype=bool)
    nbr_lists = [list(neighbors[i]) for i in range(n_nodes)]

    # Vectorized sparse CSR neighbor-mean matrix (100x faster than Python loop)
    rows_sp, cols_sp, vals_sp = [], [], []
    for i in range(n_nodes):
        nbs = nbr_lists[i]
        if nbs:
            w = 1.0 / len(nbs)
            for j in nbs:
                rows_sp.append(i)
                cols_sp.append(j)
                vals_sp.append(w)
        else:
            rows_sp.append(i)
            cols_sp.append(i)
            vals_sp.append(1.0)
    nbr_mean_mat = sparse.csr_matrix((vals_sp, (rows_sp, cols_sp)), shape=(n_nodes, n_nodes))

    # Adaptive anti-pinch clamp against opposite edges
    node_tree = cKDTree(orig_coords)
    dists_k, idxs_k = node_tree.query(orig_coords, k=min(10, n_nodes))
    local_max_snap = np.full(n_nodes, max_snap_m, dtype=np.float64)
    for i in range(n_nodes):
        excl = set(nbr_lists[i])
        excl.add(i)
        for nb in nbr_lists[i]:
            excl.update(nbr_lists[nb])
        opp_d = max_snap_m * 4.0
        for d_val, j_idx in zip(dists_k[i], idxs_k[i]):
            if int(j_idx) not in excl and d_val > 1.0:
                opp_d = float(d_val)
                break
        local_max_snap[i] = min(max_snap_m, max(1.8, opp_ratio * opp_d))

    for fld, n_iters, f_gain, w_lap, w_anc in phases_eff:
        gx_px = cv2.Sobel(fld, cv2.CV_32F, 1, 0, ksize=1, scale=0.5)
        gy_px = cv2.Sobel(fld, cv2.CV_32F, 0, 1, ksize=1, scale=0.5)
        for _ in range(n_iters):
            px = ax[0] + ax[1] * coords[:, 0] + ax[2] * coords[:, 1]
            py = ay[0] + ay[1] * coords[:, 0] + ay[2] * coords[:, 1]
            ix = np.clip(np.rint(px).astype(np.int32), 1, w_img - 2)
            iy = np.clip(np.rint(py).astype(np.int32), 1, h_img - 2)

            gx_val = gx_px[iy, ix]
            gy_val = -gy_px[iy, ix]
            g_norm = np.hypot(gx_val, gy_val) + 1e-5
            img_force = np.column_stack([gx_val / (g_norm + 0.015), gy_val / (g_norm + 0.015)]) * f_gain
            img_force[is_junction] *= 0.70

            lap = nbr_mean_mat @ coords - coords
            coords += 0.62 * img_force + w_lap * lap + w_anc * (orig_coords - coords)

            disp = coords - orig_coords
            dnorm = np.hypot(disp[:, 0], disp[:, 1])
            too_far = dnorm > local_max_snap
            if too_far.any():
                coords[too_far] = orig_coords[too_far] + disp[too_far] * (local_max_snap[too_far, None] / dnorm[too_far, None])
        del gx_px, gy_px

    simp_chains: dict[tuple[int, int], np.ndarray] = {}
    for ekey, chain in edge_chains.items():
        pts = coords[chain]
        if len(pts) > 2:
            if straight_snap:
                p0, p1 = pts[0], pts[-1]
                chord = p1 - p0
                clen = float(np.hypot(chord[0], chord[1]))
                if clen > 1e-3:
                    perp = np.abs(chord[0] * (pts[1:-1, 1] - p0[1]) - chord[1] * (pts[1:-1, 0] - p0[0])) / clen
                    max_dev = float(perp.max())
                else:
                    max_dev = 0.0
                if max_dev <= straight_tol_m:
                    simp_chains[ekey] = np.array([p0, p1], dtype=np.float64)
                    continue
            ls = LineString(pts).simplify(1.25 if straight_snap else 1.05, preserve_topology=True)
            simp_chains[ekey] = np.array(ls.coords, dtype=np.float64)
        else:
            simp_chains[ekey] = pts

    final_utm_polys = []
    for p_rings in ring_node_ids:
        out_rings = []
        for r_ids in p_rings:
            ring_pts = []
            k = len(r_ids)
            for idx in range(k):
                a, b = r_ids[idx], r_ids[(idx + 1) % k]
                if a == b:
                    continue
                ekey = (a, b) if a < b else (b, a)
                seg = simp_chains[ekey]
                ring_pts.extend((seg if a < b else seg[::-1])[:-1])
            if len(ring_pts) >= 3:
                ring_pts.append(ring_pts[0])
                out_rings.append(np.array(ring_pts, dtype=np.float64))
        final_utm_polys.append(out_rings)
    return final_utm_polys


def _fast_blur(arr: np.ndarray, sig: float) -> np.ndarray:
    """Fast 4x-downsampled Gaussian approximation for large sigmas (>= 10px)."""
    h_img, w_img = arr.shape
    if sig >= 10.0:
        ds = cv2.resize(arr, (max(1, w_img // 4), max(1, h_img // 4)), interpolation=cv2.INTER_AREA)
        b = cv2.GaussianBlur(ds, (0, 0), sigmaX=sig / 4.0)
        return cv2.resize(b, (w_img, h_img), interpolation=cv2.INTER_LINEAR)
    return cv2.GaussianBlur(arr, (0, 0), sigmaX=sig)


def extract_classified_samples(
    records: list[dict],
    utm_polys: list[list[np.ndarray]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Separates sampled UTM geometry into Tier-1 Road/Canal/River corridors (walls + interiors)
    and Tier-2 Rural farm boundaries (downweighting dense tiny urban gaothan clusters).
    """
    corridor_wall, corridor_int, rural_wall = [], [], []
    centroids, is_corridor, areas = [], [], []
    for rec, rings in zip(records, utm_polys):
        if not rings or len(rings[0]) < 4:
            is_corridor.append(False); areas.append(0.0); centroids.append([0.0, 0.0])
            continue
        p = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
        area, perim = float(p.area), float(p.length)
        compact = (4.0 * math.pi * area / (perim * perim)) if perim > 1e-3 else 1.0
        eff_w = (2.0 * area / perim) if perim > 1e-3 else 999.0
        is_corr = (rec["kind"] == "UNNUMBERED_WMS_PARCEL") and (eff_w <= 65.0) and (compact <= 0.22) and (perim >= 110.0)
        is_corridor.append(is_corr)
        areas.append(area)
        c = p.centroid
        centroids.append([c.x, c.y])

    c_arr = np.array(centroids, dtype=np.float64)
    ctree = cKDTree(c_arr) if len(c_arr) > 0 else None
    nbr_counts = np.array([len(ctree.query_ball_point(pt, r=65.0)) for pt in c_arr]) if ctree is not None else np.zeros(len(records))

    for i, (rec, rings) in enumerate(zip(records, utm_polys)):
        if not rings or len(rings[0]) < 4:
            continue
        bpts = []
        for r in rings:
            for k in range(len(r) - 1):
                p1, p2 = r[k], r[k + 1]
                d = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
                n = max(1, int(math.ceil(d / 8.0)))
                ts = np.linspace(0.0, 1.0, n, endpoint=False)[:, None]
                bpts.append(p1[None, :] + ts * (p2 - p1)[None, :])
        bpts_arr = np.vstack(bpts) if bpts else np.zeros((0, 2))

        if is_corridor[i]:
            corridor_wall.append(bpts_arr)
            p = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
            minx, miny, maxx, maxy = p.bounds
            step_i = 6.0 if areas[i] < 30000.0 else 10.0
            xs = np.arange(minx + 1.5, maxx, step_i)
            ys = np.arange(miny + 1.5, maxy, step_i)
            if len(xs) > 0 and len(ys) > 0 and len(xs) * len(ys) <= 30000:
                gx, gy = np.meshgrid(xs, ys)
                cand = np.column_stack([gx.ravel(), gy.ravel()])
                shrunk = p.buffer(-1.2)
                if not shrunk.is_empty:
                    inside = contains_xy(shrunk, cand[:, 0], cand[:, 1])
                    if inside.any():
                        corridor_int.append(cand[inside])
        else:
            if areas[i] < 900.0 and nbr_counts[i] >= 10:
                continue
            rural_wall.append(bpts_arr)

    cw = np.vstack(corridor_wall) if corridor_wall else np.zeros((0, 2))
    ci = np.vstack(corridor_int) if corridor_int else np.zeros((0, 2))
    rw = np.vstack(rural_wall) if rural_wall else np.zeros((0, 2))
    return cw, ci, rw


def _score_corridor_shift(
    dx: float,
    dy: float,
    ax: np.ndarray,
    ay: np.ndarray,
    cw: np.ndarray,
    ci: np.ndarray,
    rw: np.ndarray,
    f_cwall: np.ndarray,
    f_cint: np.ndarray,
    f_bund: np.ndarray,
    w_corr: float = 2.2,
) -> float:
    sc_r = eval_score(f_bund, rw[:, 0] + dx, rw[:, 1] + dy, ax, ay) if len(rw) > 0 else 0.0
    if len(cw) == 0 or w_corr <= 0.0:
        return sc_r
    sc_cw = eval_score(f_cwall, cw[:, 0] + dx, cw[:, 1] + dy, ax, ay)
    sc_ci = eval_score(f_cint, ci[:, 0] + dx, ci[:, 1] + dy, ax, ay) if len(ci) > 0 else 0.0
    corr_comb = 0.45 * sc_cw + 0.55 * sc_ci
    return (sc_r + w_corr * corr_comb) / (1.0 + w_corr)


def stage4a_v2_corridor_tps(
    records: list[dict],
    utm_polys: list[list[np.ndarray]],
    p_bund: np.ndarray,
    c_wall: np.ndarray,
    c_int: np.ndarray,
    patch,
) -> tuple[list[list[np.ndarray]], int, float, float]:
    """V2 Corridor-First Global Lock (+/-145m) + 2-Pass Elastic TPS (360m -> 190m)."""
    ax, ay = utm_to_px_affine_approx(patch)
    f_bund_w = (0.55 * _fast_blur(p_bund, 20.0) + 0.45 * _fast_blur(p_bund, 7.0)).astype(np.float32)
    f_cwall_w = (0.55 * _fast_blur(c_wall, 16.0) + 0.45 * _fast_blur(c_wall, 5.5)).astype(np.float32)
    f_cint_w = (0.55 * _fast_blur(c_int, 16.0) + 0.45 * _fast_blur(c_int, 5.5)).astype(np.float32)
    f_bund_m = _fast_blur(p_bund, 4.5)
    f_cwall_m = _fast_blur(c_wall, 4.0)
    f_cint_m = _fast_blur(c_int, 4.0)

    cw, ci, rw = extract_classified_samples(records, utm_polys)
    cw_s = cw[::max(1, len(cw) // 5000)] if len(cw) > 0 else cw
    ci_s = ci[::max(1, len(ci) // 5000)] if len(ci) > 0 else ci
    rw_s = rw[::max(1, len(rw) // 6000)] if len(rw) > 0 else rw

    best_sc, g_dx, g_dy = -99.0, 0.0, 0.0
    for dx in range(-145, 146, 8):
        for dy in range(-145, 146, 8):
            sc = _score_corridor_shift(dx, dy, ax, ay, cw_s, ci_s, rw_s, f_cwall_w, f_cint_w, f_bund_w, w_corr=2.2)
            prior_pen = 0.0012 * (math.hypot(dx + 24.0, dy - 18.0) / 60.0) ** 2
            if (sc - prior_pen) > best_sc:
                best_sc, g_dx, g_dy = (sc - prior_pen), float(dx), float(dy)
    for dx in np.arange(g_dx - 10, g_dx + 10.5, 2.0):
        for dy in np.arange(g_dy - 10, g_dy + 10.5, 2.0):
            sc = _score_corridor_shift(dx, dy, ax, ay, cw_s, ci_s, rw_s, f_cwall_m, f_cint_m, f_bund_m, w_corr=2.2)
            prior_pen = 0.0012 * (math.hypot(dx + 24.0, dy - 18.0) / 60.0) ** 2
            if (sc - prior_pen) > best_sc:
                best_sc, g_dx, g_dy = (sc - prior_pen), float(dx), float(dy)

    def _run_tps(cur_polys, grid_step_m, win_half_m, search_lim_m, step_m, smooth_val, fb_w, fc_w, fci_w, fb_m, fc_m, fci_m):
        c_cw, c_ci, c_rw = extract_classified_samples(records, cur_polys)
        pts_nonempty = [p for p in (c_cw, c_rw) if len(p) > 0]
        if not pts_nonempty:
            return cur_polys, 0
        all_pts = np.vstack(pts_nonempty)
        min_e, max_e = float(all_pts[:, 0].min()), float(all_pts[:, 0].max())
        min_n, max_n = float(all_pts[:, 1].min()), float(all_pts[:, 1].max())
        ge_list = np.arange(min_e + 120, max_e - 80, grid_step_m)
        gn_list = np.arange(min_n + 120, max_n - 80, grid_step_m)
        nodes = []
        for ge in ge_list:
            for gn in gn_list:
                in_cw = c_cw[(np.abs(c_cw[:, 0] - ge) <= win_half_m) & (np.abs(c_cw[:, 1] - gn) <= win_half_m)] if len(c_cw) else c_cw
                in_ci = c_ci[(np.abs(c_ci[:, 0] - ge) <= win_half_m) & (np.abs(c_ci[:, 1] - gn) <= win_half_m)] if len(c_ci) else c_ci
                in_rw = c_rw[(np.abs(c_rw[:, 0] - ge) <= win_half_m) & (np.abs(c_rw[:, 1] - gn) <= win_half_m)] if len(c_rw) else c_rw
                if len(in_cw) + len(in_rw) < 40:
                    continue
                if len(in_cw) > 250: in_cw = in_cw[::max(1, len(in_cw) // 250)]
                if len(in_ci) > 250: in_ci = in_ci[::max(1, len(in_ci) // 250)]
                if len(in_rw) > 250: in_rw = in_rw[::max(1, len(in_rw) // 250)]
                has_corr = len(in_cw) >= 18 and len(in_ci) >= 15
                wc = 2.5 if has_corr else 0.0
                scs = []
                for dx in range(-int(search_lim_m), int(search_lim_m) + 1, int(step_m)):
                    for dy in range(-int(search_lim_m), int(search_lim_m) + 1, int(step_m)):
                        scs.append((_score_corridor_shift(dx, dy, ax, ay, in_cw, in_ci, in_rw, fc_w, fci_w, fb_w, w_corr=wc), float(dx), float(dy)))
                scs.sort(key=lambda t: t[0], reverse=True)
                bsc, ldx, ldy = scs[0]
                med = float(np.median([t[0] for t in scs]))
                mad = float(np.median([abs(t[0] - med) for t in scs])) + 1e-5
                z = (bsc - med) / mad
                for dx in np.arange(ldx - step_m, ldx + step_m + 0.1, 1.5):
                    for dy in np.arange(ldy - step_m, ldy + step_m + 0.1, 1.5):
                        sc = _score_corridor_shift(dx, dy, ax, ay, in_cw, in_ci, in_rw, fc_m, fci_m, fb_m, w_corr=wc)
                        if sc > bsc:
                            bsc, ldx, ldy = sc, float(dx), float(dy)
                nodes.append({"e": float(ge), "n": float(gn), "dx": ldx, "dy": ldy, "z": float(z), "corr": has_corr})

        acc = []
        if nodes:
            xy = np.array([[nd["e"], nd["n"]] for nd in nodes])
            for nd in nodes:
                z_min = 1.8 if nd["corr"] else 2.4
                if nd["z"] < z_min:
                    continue
                dists = np.hypot(xy[:, 0] - nd["e"], xy[:, 1] - nd["n"])
                nbrs = [nodes[j] for j in np.where((dists > 10.0) & (dists <= grid_step_m * 2.5))[0]]
                if len(nbrs) >= 3:
                    mdx, mdy = np.median([n["dx"] for n in nbrs]), np.median([n["dy"] for n in nbrs])
                    if math.hypot(nd["dx"] - mdx, nd["dy"] - mdy) > (24.0 if not nd["corr"] else 35.0) and nd["z"] < 5.0:
                        continue
                acc.append(nd)

        if len(acc) >= 4:
            c_xy_list, c_dxy_list = [], []
            for nd in acc:
                rep = 3 if nd["corr"] else 1
                for k_r in range(rep):
                    jit = 0.5 * k_r
                    c_xy_list.append([nd["e"] + jit, nd["n"] - jit])
                    c_dxy_list.append([nd["dx"], nd["dy"]])
            c_xy = np.array(c_xy_list)
            centered = c_xy - c_xy.mean(axis=0)
            _, svs, _ = np.linalg.svd(centered, full_matrices=False)
            if len(svs) == 2 and svs[1] > 140.0:
                rbf = RBFInterpolator(c_xy, np.array(c_dxy_list), kernel="thin_plate_spline", smoothing=smooth_val)
                return [[r + rbf(r) for r in rings] for rings in cur_polys], len(acc)
        if acc:
            shv = np.median([[n["dx"], n["dy"]] for n in acc], axis=0)
            return [[r + shv for r in rings] for rings in cur_polys], len(acc)
        return cur_polys, 0

    g_vec = np.array([g_dx, g_dy], dtype=np.float64)
    p_glob = [[r + g_vec for r in rings] for rings in utm_polys]
    p_tps1, n1 = _run_tps(p_glob, 360.0, 320.0, 50.0, 5.0, 4.5e6, f_bund_w, f_cwall_w, f_cint_w, f_bund_m, f_cwall_m, f_cint_m)
    f_bund_f = _fast_blur(p_bund, 2.5)
    f_cwall_f = _fast_blur(c_wall, 2.2)
    f_cint_f = _fast_blur(c_int, 2.2)
    p_tps2, n2 = _run_tps(p_tps1, 190.0, 175.0, 20.0, 2.5, 1.0e6, f_bund_m, f_cwall_m, f_cint_m, f_bund_f, f_cwall_f, f_cint_f)
    return p_tps2, (n1 + n2), g_dx, g_dy


def extract_classified_v3_samples(
    records: list[dict],
    utm_polys: list[list[np.ndarray]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Extracts V3 classified UTM geometry in a single pass:
      - cw: boundary samples of roads, canals, streams & wide rivers (eff_w <= 220m when elongated compact <= 0.12)
      - road_int: interiors of narrow roads/canals (< 24m effective width)
      - water_int: interiors of rivers, wide canals & tanks (>= 24m effective width)
      - rw: rural farm parcel boundaries
      - farm_int: dry agricultural interiors (penalized if overlapping deep water)
    """
    cw, road_int, water_int, rw, farm_int = [], [], [], [], []
    centroids, is_corr, is_water, areas = [], [], [], []
    for rec, rings in zip(records, utm_polys):
        if not rings or len(rings[0]) < 4:
            is_corr.append(False); is_water.append(False); areas.append(0.0); centroids.append([0.0, 0.0])
            continue
        p = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
        area, perim = float(p.area), float(p.length)
        comp = (4.0 * math.pi * area / (perim * perim)) if perim > 1e-3 else 1.0
        ew = (2.0 * area / perim) if perim > 1e-3 else 999.0
        ic = (rec["kind"] == "UNNUMBERED_WMS_PARCEL") and (perim >= 110.0) and ((ew <= 65.0 and comp <= 0.22) or (ew <= 220.0 and comp <= 0.12))
        iw = ic and (ew >= 24.0)
        is_corr.append(ic); is_water.append(iw); areas.append(area)
        c = p.centroid
        centroids.append([c.x, c.y])

    c_arr = np.array(centroids, dtype=np.float64)
    ctree = cKDTree(c_arr) if len(c_arr) > 0 else None
    nbrs = np.array([len(ctree.query_ball_point(pt, r=65.0)) for pt in c_arr]) if ctree is not None else np.zeros(len(records))

    for i, (rec, rings) in enumerate(zip(records, utm_polys)):
        if not rings or len(rings[0]) < 4:
            continue
        bpts = []
        for r in rings:
            for k in range(len(r) - 1):
                p1, p2 = r[k], r[k + 1]
                d = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
                n = max(1, int(math.ceil(d / 8.0)))
                ts = np.linspace(0.0, 1.0, n, endpoint=False)[:, None]
                bpts.append(p1[None, :] + ts * (p2 - p1)[None, :])
        barr = np.vstack(bpts) if bpts else np.zeros((0, 2))
        p = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
        minx, miny, maxx, maxy = p.bounds
        box_area = max((maxx - minx) * (maxy - miny), 1.0)

        if is_corr[i]:
            cw.append(barr)
            step_i = max(8.0 if areas[i] < 40000.0 else 12.0, math.sqrt(box_area / 45000.0))
            xs, ys = np.arange(minx + 1.5, maxx, step_i), np.arange(miny + 1.5, maxy, step_i)
            if len(xs) > 0 and len(ys) > 0:
                gx, gy = np.meshgrid(xs, ys)
                gp = np.column_stack([gx.ravel(), gy.ravel()])
                inside = contains_xy(p, gp[:, 0], gp[:, 1])
                if inside.any():
                    (water_int if is_water[i] else road_int).append(gp[inside])
        else:
            if not (areas[i] < 900.0 and nbrs[i] >= 10):
                rw.append(barr)
            if rec["kind"] in ("SQLITE_GAT", "SPLIT_GAT_RECOVERED") and areas[i] > 400.0:
                step_f = max(10.0, min(20.0, math.sqrt(max(areas[i], 100.0) / 25.0)), math.sqrt(box_area / 2000.0))
                xs, ys = np.arange(minx + 5.0, maxx, step_f), np.arange(miny + 5.0, maxy, step_f)
                if len(xs) > 0 and len(ys) > 0:
                    gx, gy = np.meshgrid(xs, ys)
                    gp = np.column_stack([gx.ravel(), gy.ravel()])
                    inside = contains_xy(p, gp[:, 0], gp[:, 1])
                    if inside.any():
                        farm_int.append(gp[inside])

    return tuple(np.vstack(L) if L else np.zeros((0, 2), dtype=np.float64) for L in (cw, road_int, water_int, rw, farm_int))


def _score_v3_grid(
    dxs: np.ndarray, dys: np.ndarray, ax: np.ndarray, ay: np.ndarray,
    cw_a: np.ndarray, ri_a: np.ndarray, wi_a: np.ndarray, rw_a: np.ndarray, fi_a: np.ndarray,
    fcw: np.ndarray, fci: np.ndarray, fcwa: np.ndarray, fwa_max: np.ndarray, fbu: np.ndarray,
    w_corr: float = 2.2, w_wat: float = 1.0, w_dry: float = 2.0, chunk_s: int = 128,
) -> np.ndarray:
    """Vectorized NumPy evaluation of all (dx, dy) candidate shifts at once (50-100x faster)."""
    hi_img, wi_img = fbu.shape
    n_s = len(dxs)
    out = np.zeros(n_s, dtype=np.float64)
    dpx_all = ax[1] * dxs + ax[2] * dys
    dpy_all = ay[1] * dxs + ay[2] * dys

    def _accum(pts: np.ndarray, fld: np.ndarray, wt: float) -> None:
        if len(pts) == 0 or wt == 0.0:
            return
        px0 = ax[1] * pts[:, 0] + ax[2] * pts[:, 1] + ax[0]
        py0 = ay[1] * pts[:, 0] + ay[2] * pts[:, 1] + ay[0]
        for s0 in range(0, n_s, chunk_s):
            s1 = min(n_s, s0 + chunk_s)
            px = np.clip(np.rint(px0[None, :] + dpx_all[s0:s1, None]).astype(np.int32), 0, wi_img - 1)
            py = np.clip(np.rint(py0[None, :] + dpy_all[s0:s1, None]).astype(np.int32), 0, hi_img - 1)
            out[s0:s1] += wt * fld[py, px].mean(axis=1)

    _accum(cw_a, fcw, w_corr * 0.55)
    _accum(ri_a, fci, w_corr * 0.45)
    _accum(wi_a, fwa_max, w_wat)
    _accum(rw_a, fbu, 1.0)
    if w_dry > 0.0:
        _accum(fi_a, fcwa, -w_dry)
    return out


def _batch_rbf_transform(
    rbf: RBFInterpolator,
    cur_polys: list[list[np.ndarray]],
    pts_tuple: tuple[np.ndarray, ...],
) -> tuple[list[list[np.ndarray]], tuple[np.ndarray, ...]]:
    """Applies RBFInterpolator in one single vectorized call across all rings & feature arrays."""
    flat_rings = [r for rings in cur_polys for r in rings if len(r) > 0]
    if flat_rings:
        all_v = np.vstack(flat_rings)
        dv = rbf(all_v)
        off = 0
        nxt_polys = []
        for rings in cur_polys:
            out_r = []
            for r in rings:
                nr = len(r)
                if nr > 0:
                    out_r.append(r + dv[off : off + nr])
                    off += nr
                else:
                    out_r.append(r)
            nxt_polys.append(out_r)
    else:
        nxt_polys = cur_polys
    nxt_pts = tuple(a + rbf(a) if len(a) > 0 else a for a in pts_tuple)
    return nxt_polys, nxt_pts


def stage4a_v3_corridor_tps(
    records: list[dict],
    utm_polys: list[list[np.ndarray]],
    p_bund: np.ndarray,
    c_wall: np.ndarray,
    c_int: np.ndarray,
    c_wat: np.ndarray,
    patch,
) -> tuple[list[list[np.ndarray]], int, float, float]:
    """
    V3 Vectorized Water+Corridor-First Global Lock (+/-155m) + Edge-to-Edge 2-Pass Multi-Sheet TPS (270m -> 165m).
    Single-pass point extraction with water/land mutual exclusion along rivers and wide canals.
    """
    ax, ay = utm_to_px_affine_approx(patch)
    f_bu_w = (0.55 * _fast_blur(p_bund, 20.0) + 0.45 * _fast_blur(p_bund, 7.0)).astype(np.float32)
    f_cw_w = (0.55 * _fast_blur(c_wall, 16.0) + 0.45 * _fast_blur(c_wall, 5.5)).astype(np.float32)
    f_ci_w = (0.55 * _fast_blur(c_int, 16.0) + 0.45 * _fast_blur(c_int, 5.5)).astype(np.float32)
    f_wa_w = (0.55 * _fast_blur(c_wat, 18.0) + 0.45 * _fast_blur(c_wat, 6.0)).astype(np.float32)
    f_wmax_w = np.maximum(f_wa_w, 0.45 * f_ci_w)

    f_bu_m = _fast_blur(p_bund, 4.5)
    f_cw_m = _fast_blur(c_wall, 4.0)
    f_ci_m = _fast_blur(c_int, 4.0)
    f_wa_m = _fast_blur(c_wat, 4.5)
    f_wmax_m = np.maximum(f_wa_m, 0.45 * f_ci_m)

    cw0, ri0, wi0, rw0, fi0 = extract_classified_v3_samples(records, utm_polys)
    _sub = lambda a, n: a[::max(1, len(a) // n)] if len(a) > 0 else a
    cw_s, ri_s, wi_s, rw_s, fi_s = _sub(cw0, 4500), _sub(ri0, 3500), _sub(wi0, 3500), _sub(rw0, 5000), _sub(fi0, 4000)

    # De-urbanized high-pass corridor walls suppress dense rooftop clutter drift (e.g. Rui/MIDC)
    _px_per_m = float(np.hypot(ax[1], ax[2]))
    c_wall_hp = np.clip(c_wall - 0.55 * _fast_blur(c_wall, max(2.0, 40.0 * _px_per_m)), 0.0, 1.0).astype(np.float32)
    f_cwhp_w = _fast_blur(c_wall_hp, max(0.8, 9.0 * _px_per_m))
    f_cwhp_m = _fast_blur(c_wall_hp, max(0.6, 4.5 * _px_per_m))

    gx_c, gy_c = np.meshgrid(np.arange(-145, 146, 8, dtype=np.float64), np.arange(-145, 146, 8, dtype=np.float64))
    dxs_c, dys_c = gx_c.ravel(), gy_c.ravel()
    scs_c = _score_v3_grid(dxs_c, dys_c, ax, ay, cw_s, ri_s, wi_s, rw_s, fi_s, f_cwhp_w, f_ci_w, f_wa_w, f_wmax_w, f_bu_w, w_corr=2.2, w_wat=1.0, w_dry=2.0, chunk_s=64)
    scs_c -= 0.025 * ((dxs_c + 24.0) ** 2 + (dys_c - 18.0) ** 2) / 3600.0
    bi_c = int(np.argmax(scs_c))
    g_dx, g_dy = float(dxs_c[bi_c]), float(dys_c[bi_c])

    gx_r, gy_r = np.meshgrid(np.arange(g_dx - 10, g_dx + 10.5, 2.0), np.arange(g_dy - 10, g_dy + 10.5, 2.0))
    dxs_r, dys_r = gx_r.ravel(), gy_r.ravel()
    scs_r = _score_v3_grid(dxs_r, dys_r, ax, ay, cw_s, ri_s, wi_s, rw_s, fi_s, f_cwhp_m, f_ci_m, f_wa_m, f_wmax_m, f_bu_m, w_corr=2.2, w_wat=1.0, w_dry=2.0, chunk_s=64)
    scs_r -= 0.025 * ((dxs_r + 24.0) ** 2 + (dys_r - 18.0) ** 2) / 3600.0
    bi_r = int(np.argmax(scs_r))
    g_dx, g_dy = float(dxs_r[bi_r]), float(dys_r[bi_r])

    def _run_tps_pts(c_cw, c_ri, c_wi, c_rw, c_fi, cur_polys, gstep, win_h, slim, stp, smooth, fb1, fc1, fi1, fw1, fwm1, fb2, fc2, fi2, fw2, fwm2):
        pts_ne = [p for p in (c_cw, c_rw) if len(p) > 0]
        if not pts_ne:
            return cur_polys, (c_cw, c_ri, c_wi, c_rw, c_fi), 0
        all_pts = np.vstack(pts_ne)
        min_e, max_e = float(all_pts[:, 0].min()), float(all_pts[:, 0].max())
        min_n, max_n = float(all_pts[:, 1].min()), float(all_pts[:, 1].max())
        ge_list = np.arange(min_e + 40.0, max_e + 20.0, gstep)
        gn_list = np.arange(min_n + 40.0, max_n + 20.0, gstep)
        gxn, gyn = np.meshgrid(np.arange(-int(slim), int(slim) + 1, int(stp), dtype=np.float64),
                               np.arange(-int(slim), int(slim) + 1, int(stp), dtype=np.float64))
        dxs_l, dys_l = gxn.ravel(), gyn.ravel()

        nodes = []
        for ge in ge_list:
            for gn in gn_list:
                icw = c_cw[(np.abs(c_cw[:, 0] - ge) <= win_h) & (np.abs(c_cw[:, 1] - gn) <= win_h)] if len(c_cw) else c_cw
                iri = c_ri[(np.abs(c_ri[:, 0] - ge) <= win_h) & (np.abs(c_ri[:, 1] - gn) <= win_h)] if len(c_ri) else c_ri
                iwi = c_wi[(np.abs(c_wi[:, 0] - ge) <= win_h) & (np.abs(c_wi[:, 1] - gn) <= win_h)] if len(c_wi) else c_wi
                irw = c_rw[(np.abs(c_rw[:, 0] - ge) <= win_h) & (np.abs(c_rw[:, 1] - gn) <= win_h)] if len(c_rw) else c_rw
                ifi = c_fi[(np.abs(c_fi[:, 0] - ge) <= win_h) & (np.abs(c_fi[:, 1] - gn) <= win_h)] if len(c_fi) else c_fi
                if len(icw) + len(irw) + len(iwi) < 25:
                    continue
                icw, iri, iwi, irw, ifi = _sub(icw, 250), _sub(iri, 250), _sub(iwi, 250), _sub(irw, 250), _sub(ifi, 250)
                has_c = (len(icw) >= 15 and len(iri) >= 12) or (len(iwi) >= 12)
                has_w = len(iwi) >= 12
                wc = 2.4 if has_c else 0.0
                ww = 3.2 if has_w else 0.0
                wd = 2.6 if (has_w or len(ifi) >= 20) else 0.0

                scs = _score_v3_grid(dxs_l, dys_l, ax, ay, icw, iri, iwi, irw, ifi, fc1, fi1, fw1, fwm1, fb1, wc, ww, wd, chunk_s=180)
                bi = int(np.argmax(scs))
                ldx0, ldy0 = float(dxs_l[bi]), float(dys_l[bi])
                med = float(np.median(scs))
                mad = float(np.median(np.abs(scs - med))) + 1e-5
                z = (float(scs[bi]) - med) / mad

                fxg, fyg = np.meshgrid(np.arange(ldx0 - stp, ldx0 + stp + 0.1, 1.5), np.arange(ldy0 - stp, ldy0 + stp + 0.1, 1.5))
                fdxs, fdys = fxg.ravel(), fyg.ravel()
                fscs = _score_v3_grid(fdxs, fdys, ax, ay, icw, iri, iwi, irw, ifi, fc2, fi2, fw2, fwm2, fb2, wc, ww, wd, chunk_s=128)
                fbi = int(np.argmax(fscs))
                nodes.append({"e": float(ge), "n": float(gn), "dx": float(fdxs[fbi]), "dy": float(fdys[fbi]), "z": float(z), "corr": has_c or has_w})

        acc = []
        if nodes:
            xy = np.array([[nd["e"], nd["n"]] for nd in nodes])
            for nd in nodes:
                if nd["z"] < (1.5 if nd["corr"] else 2.2):
                    continue
                ds = np.hypot(xy[:, 0] - nd["e"], xy[:, 1] - nd["n"])
                nbrs = [nodes[j] for j in np.where((ds > 10.0) & (ds <= gstep * 2.4))[0]]
                if len(nbrs) >= 3:
                    mdx, mdy = np.median([n["dx"] for n in nbrs]), np.median([n["dy"] for n in nbrs])
                    if math.hypot(nd["dx"] - mdx, nd["dy"] - mdy) > (55.0 if nd["corr"] else 35.0) and nd["z"] < 4.5:
                        continue
                acc.append(nd)

        if len(acc) >= 4:
            cxy, cd = [], []
            for nd in acc:
                for kr in range(2 if nd["corr"] else 1):
                    cxy.append([nd["e"] + 0.5 * kr, nd["n"] - 0.5 * kr])
                    cd.append([nd["dx"], nd["dy"]])
            cxy_a = np.array(cxy)
            _, svs, _ = np.linalg.svd(cxy_a - cxy_a.mean(axis=0), full_matrices=False)
            if len(svs) == 2 and svs[1] > 100.0:
                rbf = RBFInterpolator(cxy_a, np.array(cd), kernel="thin_plate_spline", smoothing=smooth)
                nxt_polys, nxt_pts = _batch_rbf_transform(rbf, cur_polys, (c_cw, c_ri, c_wi, c_rw, c_fi))
                return nxt_polys, nxt_pts, len(acc)
        if acc:
            shv = np.median([[n["dx"], n["dy"]] for n in acc], axis=0)
            nxt_polys = [[r + shv for r in rings] for rings in cur_polys]
            nxt_pts = tuple(a + shv if len(a) else a for a in (c_cw, c_ri, c_wi, c_rw, c_fi))
            return nxt_polys, nxt_pts, len(acc)
        return cur_polys, (c_cw, c_ri, c_wi, c_rw, c_fi), 0

    gv = np.array([g_dx, g_dy], dtype=np.float64)
    p_g = [[r + gv for r in rings] for rings in utm_polys]
    cw_g, ri_g, wi_g, rw_g, fi_g = tuple(a + gv if len(a) else a for a in (cw0, ri0, wi0, rw0, fi0))
    p1, pts1, n1 = _run_tps_pts(cw_g, ri_g, wi_g, rw_g, fi_g, p_g, 270.0, 245.0, 65.0, 5.0, 1.5e6,
                                f_bu_w, f_cw_w, f_ci_w, f_wa_w, f_wmax_w, f_bu_m, f_cw_m, f_ci_m, f_wa_m, f_wmax_m)
    del f_bu_w, f_cw_w, f_ci_w, f_wa_w, f_wmax_w
    f_bu_f = _fast_blur(p_bund, 2.5)
    f_cw_f = _fast_blur(c_wall, 2.2)
    f_ci_f = _fast_blur(c_int, 2.2)
    f_wa_f = _fast_blur(c_wat, 2.5)
    f_wmax_f = np.maximum(f_wa_f, 0.45 * f_ci_f)
    p2, _, n2 = _run_tps_pts(*pts1, p1, 165.0, 145.0, 24.0, 2.0, 2.8e5,
                             f_bu_m, f_cw_m, f_ci_m, f_wa_m, f_wmax_m, f_bu_f, f_cw_f, f_ci_f, f_wa_f, f_wmax_f)
    return p2, (n1 + n2), g_dx, g_dy


def stage4b_v2_annealed_snap(
    warped_polys: list[list[np.ndarray]],
    p_bund: np.ndarray,
    c_wall: np.ndarray,
    patch,
    max_snap_m: float = 14.5,
    densify_m: float = 14.0,
) -> list[list[np.ndarray]]:
    """3-scale annealed topology snapping onto curbs & bunds without road pinching."""
    s_field = np.maximum(p_bund, 0.95 * c_wall).astype(np.float32)
    f_wide = _fast_blur(s_field, 10.5)
    f_mid = _fast_blur(s_field, 4.8)
    f_fine = _fast_blur(s_field, 1.8)
    del s_field
    phases = [
        (f_wide, 16, 1.25, 0.36, 0.015),
        (f_mid,  16, 1.00, 0.32, 0.020),
        (f_fine, 18, 0.72, 0.28, 0.028),
    ]
    return stage4b_shared_topology_snap(
        warped_polys, None, patch,
        max_snap_m=max_snap_m, densify_m=densify_m,
        phases=phases, opp_ratio=0.40,
    )


def stage4a_v4_corridor_tps(
    records: list[dict],
    utm_polys: list[list[np.ndarray]],
    p_bund: np.ndarray,
    c_wall: np.ndarray,
    c_int: np.ndarray,
    c_wat: np.ndarray,
    patch,
    anchor_raw_utm: np.ndarray | None = None,
    anchor_aligned_utm: np.ndarray | None = None,
) -> tuple[list[list[np.ndarray]], int, float, float]:
    """
    V4 Seam-Locked 2-Pass Corridor+Water TPS:
    Identical global water+corridor lock as V3, plus optional shared-border anchor constraints
    (from Malegaon Khurd gold / finalized neighbor villages) and denser Pass-2 TPS (125m grid)
    so inter-village borders lock flush without losing interior parcel geometry.
    """
    ax, ay = utm_to_px_affine_approx(patch)
    cw0, ri0, wi0, rw0, fi0 = extract_classified_v3_samples(records, utm_polys)

    f_bu_w = (0.55 * _fast_blur(p_bund, 20.0) + 0.45 * _fast_blur(p_bund, 7.0)).astype(np.float32)
    f_cw_w = (0.55 * _fast_blur(c_wall, 16.0) + 0.45 * _fast_blur(c_wall, 5.5)).astype(np.float32)
    f_ci_w = (0.55 * _fast_blur(c_int, 16.0) + 0.45 * _fast_blur(c_int, 5.5)).astype(np.float32)
    f_wa_w = (0.55 * _fast_blur(c_wat, 18.0) + 0.45 * _fast_blur(c_wat, 6.0)).astype(np.float32)
    f_wmax_w = np.maximum(f_wa_w, 0.45 * f_ci_w)

    f_bu_m = _fast_blur(p_bund, 4.5)
    f_cw_m = _fast_blur(c_wall, 4.0)
    f_ci_m = _fast_blur(c_int, 4.0)
    f_wa_m = _fast_blur(c_wat, 4.5)
    f_wmax_m = np.maximum(f_wa_m, 0.45 * f_ci_m)

    _sub = lambda a, cap: a[::max(1, len(a) // cap)] if len(a) > cap else a

    scw, sri, swi, srw, sfi = _sub(cw0, 4500), _sub(ri0, 3500), _sub(wi0, 3500), _sub(rw0, 5000), _sub(fi0, 4000)
    _px_per_m = float(np.hypot(ax[1], ax[2]))
    c_wall_hp = np.clip(c_wall - 0.55 * _fast_blur(c_wall, max(2.0, 40.0 * _px_per_m)), 0.0, 1.0).astype(np.float32)
    f_cwhp_w = _fast_blur(c_wall_hp, max(0.8, 9.0 * _px_per_m))
    f_cwhp_m = _fast_blur(c_wall_hp, max(0.6, 4.5 * _px_per_m))

    gx_c, gy_c = np.meshgrid(np.arange(-145, 146, 8, dtype=np.float64),
                             np.arange(-145, 146, 8, dtype=np.float64))
    dxs_c, dys_c = gx_c.ravel(), gy_c.ravel()
    scs_c = _score_v3_grid(dxs_c, dys_c, ax, ay, scw, sri, swi, srw, sfi,
                           f_cwhp_w, f_ci_w, f_wa_w, f_wmax_w, f_bu_w, w_corr=2.2, w_wat=1.0, w_dry=2.0, chunk_s=64)
    scs_c -= 0.025 * ((dxs_c + 24.0) ** 2 + (dys_c - 18.0) ** 2) / 3600.0
    bi_c = int(np.argmax(scs_c))
    dx0, dy0 = float(dxs_c[bi_c]), float(dys_c[bi_c])

    gx_r, gy_r = np.meshgrid(np.arange(dx0 - 10, dx0 + 10.5, 2.0),
                             np.arange(dy0 - 10, dy0 + 10.5, 2.0))
    dxs_r, dys_r = gx_r.ravel(), gy_r.ravel()
    scs_r = _score_v3_grid(dxs_r, dys_r, ax, ay, scw, sri, swi, srw, sfi,
                           f_cwhp_m, f_ci_m, f_wa_m, f_wmax_m, f_bu_m, w_corr=2.2, w_wat=1.0, w_dry=2.0, chunk_s=64)
    scs_r -= 0.025 * ((dxs_r + 24.0) ** 2 + (dys_r - 18.0) ** 2) / 3600.0
    bi_r = int(np.argmax(scs_r))
    g_dx, g_dy = float(dxs_r[bi_r]), float(dys_r[bi_r])

    def _run_tps_pts(c_cw, c_ri, c_wi, c_rw, c_fi, cur_polys, cur_anc, tgt_anc,
                     gstep, win_h, slim, stp, smooth, fb1, fc1, fi1, fw1, fwm1, fb2, fc2, fi2, fw2, fwm2):
        pts_ne = [p for p in (c_cw, c_rw) if len(p) > 0]
        if not pts_ne:
            return cur_polys, (c_cw, c_ri, c_wi, c_rw, c_fi), cur_anc, 0
        all_pts = np.vstack(pts_ne)
        min_e, max_e = float(all_pts[:, 0].min()), float(all_pts[:, 0].max())
        min_n, max_n = float(all_pts[:, 1].min()), float(all_pts[:, 1].max())
        ge_list = np.arange(min_e + 40.0, max_e + 20.0, gstep)
        gn_list = np.arange(min_n + 40.0, max_n + 20.0, gstep)
        gxn, gyn = np.meshgrid(np.arange(-int(slim), int(slim) + 1, int(stp), dtype=np.float64),
                               np.arange(-int(slim), int(slim) + 1, int(stp), dtype=np.float64))
        dxs_l, dys_l = gxn.ravel(), gyn.ravel()

        nodes = []
        for ge in ge_list:
            for gn in gn_list:
                icw = c_cw[(np.abs(c_cw[:, 0] - ge) <= win_h) & (np.abs(c_cw[:, 1] - gn) <= win_h)] if len(c_cw) else c_cw
                iri = c_ri[(np.abs(c_ri[:, 0] - ge) <= win_h) & (np.abs(c_ri[:, 1] - gn) <= win_h)] if len(c_ri) else c_ri
                iwi = c_wi[(np.abs(c_wi[:, 0] - ge) <= win_h) & (np.abs(c_wi[:, 1] - gn) <= win_h)] if len(c_wi) else c_wi
                irw = c_rw[(np.abs(c_rw[:, 0] - ge) <= win_h) & (np.abs(c_rw[:, 1] - gn) <= win_h)] if len(c_rw) else c_rw
                ifi = c_fi[(np.abs(c_fi[:, 0] - ge) <= win_h) & (np.abs(c_fi[:, 1] - gn) <= win_h)] if len(c_fi) else c_fi
                if len(icw) + len(irw) + len(iwi) < 25:
                    continue
                icw, iri, iwi, irw, ifi = _sub(icw, 250), _sub(iri, 250), _sub(iwi, 250), _sub(irw, 250), _sub(ifi, 250)
                has_c = (len(icw) >= 15 and len(iri) >= 12) or (len(iwi) >= 12)
                has_w = len(iwi) >= 12
                wc = 2.4 if has_c else 0.0
                ww = 3.2 if has_w else 0.0
                wd = 2.6 if (has_w or len(ifi) >= 20) else 0.0

                scs = _score_v3_grid(dxs_l, dys_l, ax, ay, icw, iri, iwi, irw, ifi, fc1, fi1, fw1, fwm1, fb1, wc, ww, wd, chunk_s=180)
                bi = int(np.argmax(scs))
                ldx0, ldy0 = float(dxs_l[bi]), float(dys_l[bi])
                med = float(np.median(scs))
                mad = float(np.median(np.abs(scs - med))) + 1e-5
                z = (float(scs[bi]) - med) / mad

                fxg, fyg = np.meshgrid(np.arange(ldx0 - stp, ldx0 + stp + 0.1, 1.5), np.arange(ldy0 - stp, ldy0 + stp + 0.1, 1.5))
                fdxs, fdys = fxg.ravel(), fyg.ravel()
                fscs = _score_v3_grid(fdxs, fdys, ax, ay, icw, iri, iwi, irw, ifi, fc2, fi2, fw2, fwm2, fb2, wc, ww, wd, chunk_s=128)
                fbi = int(np.argmax(fscs))
                nodes.append({"e": float(ge), "n": float(gn), "dx": float(fdxs[fbi]), "dy": float(fdys[fbi]), "z": float(z), "corr": has_c or has_w})

        acc = []
        if nodes:
            xy = np.array([[nd["e"], nd["n"]] for nd in nodes])
            for nd in nodes:
                if nd["z"] < (1.4 if nd["corr"] else 2.0):
                    continue
                ds = np.hypot(xy[:, 0] - nd["e"], xy[:, 1] - nd["n"])
                nbrs = [nodes[j] for j in np.where((ds > 10.0) & (ds <= gstep * 2.4))[0]]
                if len(nbrs) >= 3:
                    mdx, mdy = np.median([n["dx"] for n in nbrs]), np.median([n["dy"] for n in nbrs])
                    if math.hypot(nd["dx"] - mdx, nd["dy"] - mdy) > (55.0 if nd["corr"] else 35.0) and nd["z"] < 4.5:
                        continue
                acc.append(nd)

        cxy, cd = [], []
        for nd in acc:
            for kr in range(2 if nd["corr"] else 1):
                cxy.append([nd["e"] + 0.5 * kr, nd["n"] - 0.5 * kr])
                cd.append([nd["dx"], nd["dy"]])

        if cur_anc is not None and tgt_anc is not None and len(cur_anc) > 0:
            anc_disp = tgt_anc - cur_anc
            anc_norm = np.hypot(anc_disp[:, 0], anc_disp[:, 1])
            keep_m = anc_norm <= 160.0
            for ap, ad in zip(cur_anc[keep_m], anc_disp[keep_m]):
                for kr in range(3):
                    cxy.append([float(ap[0]) + 0.35 * kr, float(ap[1]) - 0.35 * kr])
                    cd.append([float(ad[0]), float(ad[1])])

        if len(cxy) >= 4:
            cxy_a = np.array(cxy, dtype=np.float64)
            _, svs, _ = np.linalg.svd(cxy_a - cxy_a.mean(axis=0), full_matrices=False)
            if len(svs) == 2 and svs[1] > 100.0:
                rbf = RBFInterpolator(cxy_a, np.array(cd, dtype=np.float64), kernel="thin_plate_spline", smoothing=smooth)
                nxt_polys, nxt_pts = _batch_rbf_transform(rbf, cur_polys, (c_cw, c_ri, c_wi, c_rw, c_fi))
                nxt_anc = cur_anc + rbf(cur_anc) if (cur_anc is not None and len(cur_anc) > 0) else cur_anc
                return nxt_polys, nxt_pts, nxt_anc, len(acc)
        if acc:
            shv = np.median([[n["dx"], n["dy"]] for n in acc], axis=0)
            nxt_polys = [[r + shv for r in rings] for rings in cur_polys]
            nxt_pts = tuple(a + shv if len(a) else a for a in (c_cw, c_ri, c_wi, c_rw, c_fi))
            nxt_anc = (cur_anc + shv) if (cur_anc is not None and len(cur_anc) > 0) else cur_anc
            return nxt_polys, nxt_pts, nxt_anc, len(acc)
        return cur_polys, (c_cw, c_ri, c_wi, c_rw, c_fi), cur_anc, 0

    gv = np.array([g_dx, g_dy], dtype=np.float64)
    p_g = [[r + gv for r in rings] for rings in utm_polys]
    cw_g, ri_g, wi_g, rw_g, fi_g = tuple(a + gv if len(a) else a for a in (cw0, ri0, wi0, rw0, fi0))
    anc_g = (anchor_raw_utm + gv) if (anchor_raw_utm is not None and len(anchor_raw_utm) > 0) else None
    p1, pts1, anc1, n1 = _run_tps_pts(
        cw_g, ri_g, wi_g, rw_g, fi_g, p_g, anc_g, anchor_aligned_utm,
        245.0, 235.0, 65.0, 5.0, 1.2e6,
        f_bu_w, f_cw_w, f_ci_w, f_wa_w, f_wmax_w, f_bu_m, f_cw_m, f_ci_m, f_wa_m, f_wmax_m,
    )
    del f_bu_w, f_cw_w, f_ci_w, f_wa_w, f_wmax_w
    f_bu_f = _fast_blur(p_bund, 2.5)
    f_cw_f = _fast_blur(c_wall, 2.2)
    f_ci_f = _fast_blur(c_int, 2.2)
    f_wa_f = _fast_blur(c_wat, 2.5)
    f_wmax_f = np.maximum(f_wa_f, 0.45 * f_ci_f)
    p2, _, _, n2 = _run_tps_pts(
        *pts1, p1, anc1, anchor_aligned_utm,
        125.0, 125.0, 26.0, 2.0, 1.8e5,
        f_bu_m, f_cw_m, f_ci_m, f_wa_m, f_wmax_m, f_bu_f, f_cw_f, f_ci_f, f_wa_f, f_wmax_f,
    )
    return p2, (n1 + n2), g_dx, g_dy


def stage4b_v4_straight_snap(
    warped_polys: list[list[np.ndarray]],
    p_bund: np.ndarray,
    c_wall: np.ndarray,
    patch,
    max_snap_m: float = 15.0,
    densify_m: float = 12.0,
) -> list[list[np.ndarray]]:
    """
    V4 Straight-Edge Locked Topology Snapping:
    Preserves crisp straight parcel boundaries between shared corner junctions (no waviness)
    while allowing genuinely curved roads/streams to follow ground curves cleanly.
    """
    s_field = np.maximum(p_bund, 0.95 * c_wall).astype(np.float32)
    f_wide = _fast_blur(s_field, 10.5)
    f_mid = _fast_blur(s_field, 4.8)
    f_fine = _fast_blur(s_field, 1.8)
    del s_field
    phases = [
        (f_wide, 16, 1.25, 0.36, 0.015),
        (f_mid,  16, 1.00, 0.32, 0.020),
        (f_fine, 18, 0.72, 0.28, 0.028),
    ]
    return stage4b_shared_topology_snap(
        warped_polys, None, patch,
        max_snap_m=max_snap_m, densify_m=densify_m,
        phases=phases, opp_ratio=0.40,
        straight_snap=True, straight_tol_m=5.0,
    )


def resolve_locked_overlaps(
    final_utm_polys: list[list[np.ndarray]],
    locked_neighbor_geoms: list,
) -> tuple[list[list[np.ndarray]], float]:
    """
    Clips any residual boundary overlap against already-locked neighbor village geometries
    (e.g. Malegaon_Khurd Gold or earlier BFS neighbors) so cross-village overlap drops to 0.00 Ha.
    """
    if not locked_neighbor_geoms:
        return final_utm_polys, 0.0
    from shapely.ops import unary_union
    from shapely.validation import make_valid

    locked_union = unary_union(locked_neighbor_geoms)
    if not locked_union.is_valid:
        locked_union = make_valid(locked_union)
    l_minx, l_miny, l_maxx, l_maxy = locked_union.bounds

    out_polys: list[list[np.ndarray]] = []
    trimmed_m2 = 0.0
    for rings in final_utm_polys:
        if not rings or len(rings[0]) < 4:
            out_polys.append(rings)
            continue
        p = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
        if not p.is_valid:
            p = make_valid(p)
        px0, py0, px1, py1 = p.bounds
        if px1 < l_minx or px0 > l_maxx or py1 < l_miny or py0 > l_maxy:
            out_polys.append(rings)
            continue
        inter = p.intersection(locked_union)
        if inter.is_empty or inter.area <= 0.5:
            out_polys.append(rings)
            continue
        trimmed_m2 += float(inter.area)
        diff = p.difference(locked_union)
        if not diff.is_valid:
            diff = make_valid(diff)
        kept = _extract_dominant_polygon(diff)
        if kept is None or kept.area < 5.0:
            out_polys.append(rings)
            continue
        new_rings = [np.array(kept.exterior.coords, dtype=np.float64)]
        for hole in kept.interiors:
            new_rings.append(np.array(hole.coords, dtype=np.float64))
        out_polys.append(new_rings)
    return out_polys, trimmed_m2 / 10000.0


def export_village_outputs(
    vname_mr: str,
    vname_en: str,
    vcode: str,
    records: list[dict],
    final_utm_polys: list[list[np.ndarray]],
    out_kml_path: str,
    out_json_gz_path: str,
    extra_meta: dict,
    fallback_utm_polys: list[list[np.ndarray]] | None = None,
) -> dict:
    valid_polys = []
    repaired = 0
    folder_main, folder_split, folder_public, folder_labels = [], [], [], []
    saved_features = []

    header = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>{xml_escape(vname_en)} Aligned Gat Boundaries</name>
    <open>1</open>
    <description>SoilPilot Complete BhuNaksha Coverage + AI Ground Aligned for {vname_en} ({vname_mr}), Baramati Taluka, Pune District.</description>
    <Style id="yellowGat">
      <LineStyle><color>ff00ffff</color><width>2.4</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="amberSplit">
      <LineStyle><color>ff00bfff</color><width>2.2</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="cyanPublic">
      <LineStyle><color>ffffff00</color><width>1.5</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="gatLabelPin">
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>ffffffff</color><scale>0.75</scale></LabelStyle>
    </Style>
"""

    def _safe_valid_poly(utm_rings):
        if not utm_rings or len(utm_rings[0]) < 4:
            return None, False
        p = Polygon(utm_rings[0], utm_rings[1:] if len(utm_rings) > 1 else None)
        was_rep = False
        if not p.is_valid:
            was_rep = True
            p = _extract_dominant_polygon(make_valid(p))
        if p is None or p.geom_type != "Polygon" or p.is_empty:
            return None, was_rep
        return p, was_rep

    for rec_i, (rec, utm_rings) in enumerate(zip(records, final_utm_polys)):
        poly, was_rep = _safe_valid_poly(utm_rings)
        if was_rep:
            repaired += 1
        # Safeguard official SQLITE_GAT: if snapped ring collapsed, fall back cleanly to valid warped geometry
        if (poly is None or poly.area < 1.0) and rec["kind"] == "SQLITE_GAT" and fallback_utm_polys is not None:
            poly, fb_rep = _safe_valid_poly(fallback_utm_polys[rec_i])
            if fb_rep:
                repaired += 1
        if poly is None or poly.geom_type != "Polygon" or poly.is_empty:
            continue
        valid_polys.append(poly)

        ext_ll = [[round(x, 7), round(y, 7)] for x, y in lonlat_ring(np.array(poly.exterior.coords, dtype=np.float64))]
        ints_ll = [
            [[round(x, 7), round(y, 7)] for x, y in lonlat_ring(np.array(ir.coords, dtype=np.float64))]
            for ir in poly.interiors
        ]
        ints_ll = [ir for ir in ints_ll if len({(pt[0], pt[1]) for pt in ir}) >= 3]
        p_ll = Polygon(ext_ll, ints_ll)
        if not p_ll.is_valid:
            repaired += 1
            p_ll = _extract_dominant_polygon(make_valid(p_ll))
            if p_ll is None or p_ll.geom_type != "Polygon" or p_ll.is_empty:
                continue
            ext_ll = [[round(x, 7), round(y, 7)] for x, y in p_ll.exterior.coords]
            ints_ll = [
                [[round(x, 7), round(y, 7)] for x, y in ir.coords]
                for ir in p_ll.interiors
            ]
            ints_ll = [ir for ir in ints_ll if len({(pt[0], pt[1]) for pt in ir}) >= 3]
        outer_str = " ".join(f"{p[0]},{p[1]},0" for p in ext_ll)

        poly_xml = [
            f"""        <Polygon>
          <extrude>0</extrude><tessellate>1</tessellate><altitudeMode>clampToGround</altitudeMode>
          <outerBoundaryIs><LinearRing><coordinates>{outer_str}</coordinates></LinearRing></outerBoundaryIs>"""
        ]
        for ir_ll in ints_ll:
            in_str = " ".join(f"{p[0]},{p[1]},0" for p in ir_ll)
            poly_xml.append(f"          <innerBoundaryIs><LinearRing><coordinates>{in_str}</coordinates></LinearRing></innerBoundaryIs>")
        poly_xml.append("        </Polygon>")

        calc_ha = poly.area / 10000.0
        kind = rec["kind"]
        gat_label = rec["gat_no"]
        holders = rec.get("owners", [])
        if holders:
            h_lines = [
                f"• {h['name']}" + (f" (Khata: {h['khata']})" if h["khata"] else "") + (f" - {h['area']} Ha" if h["area"] else "")
                for h in holders
            ]
            holders_html = f"<br/><b>7/12 Landholders ({len(holders)}):</b><br/>" + "<br/>".join(h_lines)
        else:
            holders_html = "<br/><b>7/12 Landholders:</b> <i>Not listed / Public / Road / River / Unlinked</i>"

        if kind == "SQLITE_GAT":
            style_ref, target_list = "#yellowGat", folder_main
            source_note = "Official BhuNaksha DB + AI Ground Snapped"
        elif kind == "SPLIT_GAT_RECOVERED":
            style_ref, target_list = "#amberSplit", folder_split
            source_note = f"Split Part of Gat {gat_label} (Recovered from Official BhuNaksha WMS)"
        else:
            style_ref, target_list = "#cyanPublic", folder_public
            source_note = "Unnumbered Official BhuNaksha WMS Polygon (Road / River / Stream / Public)"

        pm = f"""      <Placemark>
        <name>{xml_escape(str(gat_label))}</name>
        <styleUrl>{style_ref}</styleUrl>
        <description><![CDATA[
          <b>Village:</b> {vname_mr} ({vname_en})<br/>
          <b>Gat / Label:</b> {gat_label}<br/>
          <b>Aligned Area:</b> {poly.area:.1f} m² ({calc_ha:.4f} Ha)<br/>
          <b>Source:</b> {source_note}<br/>
          {holders_html}
        ]]></description>
{chr(10).join(poly_xml)}
      </Placemark>"""
        target_list.append(pm)

        if kind in ("SQLITE_GAT", "SPLIT_GAT_RECOVERED"):
            rp = poly.representative_point()
            c_ll = lonlat_ring(np.array([[rp.x, rp.y]], dtype=np.float64))[0]
            lbl_text = gat_label if kind == "SQLITE_GAT" else f"{gat_label}*"
            folder_labels.append(
                f"""      <Placemark>
        <name>{xml_escape(str(lbl_text))}</name>
        <styleUrl>#gatLabelPin</styleUrl>
        <Point><coordinates>{c_ll[0]:.7f},{c_ll[1]:.7f},0</coordinates></Point>
      </Placemark>"""
            )

        saved_features.append(
            {
                "kind": kind,
                "gat_no": gat_label,
                "area_sqm": round(poly.area, 2),
                "recorded_area_ha": rec.get("recorded_area_ha"),
                "owners_count": len(holders),
                "rings_ll": [ext_ll] + ints_ll,
            }
        )

    xml_out = [
        header,
        f"    <Folder><name>1. Official 7/12 Gats ({len(folder_main)} Gats - Yellow)</name><open>1</open>\n" + "\n".join(folder_main) + "\n    </Folder>",
        f"    <Folder><name>2. Recovered Split Gats ({len(folder_split)} Parts - Amber)</name><open>0</open>\n" + "\n".join(folder_split) + "\n    </Folder>",
        f"    <Folder><name>3. Roads, River, Streams &amp; Unnumbered Parcels ({len(folder_public)} Polygons - Cyan)</name><open>0</open>\n" + "\n".join(folder_public) + "\n    </Folder>",
        f"    <Folder><name>4. Gat Number Labels ({len(folder_labels)} Pins - Toggle On/Off)</name><visibility>1</visibility>\n" + "\n".join(folder_labels) + "\n    </Folder>",
        "  </Document>\n</kml>\n",
    ]
    with open(out_kml_path, "w", encoding="utf-8") as f:
        f.write("\n".join(xml_out))

    sum_area = sum(p.area for p in valid_polys)
    union_area = unary_union(valid_polys).area if valid_polys else 0.0
    overlap_pct = max(0.0, (sum_area - union_area) / sum_area * 100.0) if sum_area > 0 else 0.0

    audit = {
        "village_en": vname_en,
        "village_mr": vname_mr,
        "village_code": vcode,
        "total_exported_polygons": len(valid_polys),
        "official_sqlite_gats": len(folder_main),
        "recovered_split_gats": len(folder_split),
        "recovered_public_unnumbered": len(folder_public),
        "repaired_invalid": repaired,
        "all_valid": all(p.is_valid for p in valid_polys),
        "total_union_ha": round(union_area / 10000.0, 2),
        "overlap_pct": round(overlap_pct, 4),
        **extra_meta,
    }
    with gzip.open(out_json_gz_path, "wt", encoding="utf-8") as gz:
        json.dump({"audit": audit, "features": saved_features}, gz, ensure_ascii=False)
    return audit
