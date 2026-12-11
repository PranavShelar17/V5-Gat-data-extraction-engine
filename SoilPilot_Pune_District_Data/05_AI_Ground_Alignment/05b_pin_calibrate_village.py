r"""
Step 5B Google Earth Pin / Path Calibration Tool (100% Exact Local & Village Rubber-Sheeting):

Lets you polish any remaining sub-meter or bare-soil plot/road/canal offset directly from Google Earth Pro
while preserving 100% shared topology (adjacent Gats share vertices and never split apart or overlap) and all 7/12 holders.

HOW TO USE IN GOOGLE EARTH PRO:
  Method A (Easiest - 'Add Path'):
    1. Open Baramati_Whole_Aligned_Gat_Map.kmz (or <Village>.kml) in Google Earth Pro.
    2. Create a temporary folder (e.g., 'Supa_Pins').
    3. Click 'Add Path', click ONCE on the misaligned yellow/cyan KML boundary vertex,
       and click SECOND on the exact ground bund/road/canal edge in satellite imagery.
       (Optional: click an already-aligned point with a 0m single/same-point pin or name a Placemark 'anchor' to lock it!)
    4. Repeat at any roads, canals, or field corners needing adjustment, right-click the folder -> Save Place As -> pins.kml (or .kmz).

  Method B (Paired Points):
    Drop paired 'Add Placemark' pins named '1_raw' & '1_true' (or 'road_before' & 'road_after').

THEN RUN:
  python 05b_pin_calibrate_village.py --village Supa --pins C:\path\to\Supa_Pins.kml --repackage
"""

import argparse
import gzip
import json
import math
import os
import re
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
VILLAGES_DIR = os.path.join(AI_ROOT, "outputs", "baramati_117_villages")
sys.path.insert(0, AI_ROOT)

from alignment_core import export_village_outputs, utm_ring  # noqa: E402
from geo_utils import load_village_fields  # noqa: E402


def _read_kml_text(path: str) -> str:
    if path.lower().endswith(".kmz"):
        with zipfile.ZipFile(path, "r") as zf:
            kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
            if not kml_names:
                raise FileNotFoundError(f"No .kml entry inside {path}")
            target = "doc.kml" if "doc.kml" in kml_names else kml_names[0]
            return zf.read(target).decode("utf-8", errors="replace")
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _parse_coords(coord_str: str) -> list[tuple[float, float]]:
    pts = []
    for tok in coord_str.strip().split():
        parts = tok.split(",")
        if len(parts) >= 2:
            pts.append((float(parts[0]), float(parts[1])))
    return pts


def parse_google_earth_pins(pins_path: str) -> tuple[np.ndarray, np.ndarray]:
    """
    Parses LineString displacement vectors (first -> last vertex) and paired before/after Points
    plus explicit 'anchor'/'lock' zero-shift Points into (src_lonlat, dst_lonlat).
    """
    xml_text = _read_kml_text(pins_path)
    root = ET.fromstring(xml_text)

    def _strip_ns(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    raw_src, raw_dst = [], []
    named_pts: dict[str, tuple[float, float]] = {}

    for pm in root.iter():
        if _strip_ns(pm.tag) != "Placemark":
            continue
        name = ""
        line_coords = None
        pt_coords = None
        for ch in pm.iter():
            t = _strip_ns(ch.tag)
            if t == "name" and ch.text and not name:
                name = ch.text.strip()
            elif t == "LineString":
                for sub in ch.iter():
                    if _strip_ns(sub.tag) == "coordinates" and sub.text:
                        line_coords = _parse_coords(sub.text)
            elif t == "Point":
                for sub in ch.iter():
                    if _strip_ns(sub.tag) == "coordinates" and sub.text:
                        c = _parse_coords(sub.text)
                        if c:
                            pt_coords = c[0]

        if line_coords and len(line_coords) >= 2:
            raw_src.append(line_coords[0])
            raw_dst.append(line_coords[-1])
        elif line_coords and len(line_coords) == 1:
            raw_src.append(line_coords[0])
            raw_dst.append(line_coords[0])
        elif pt_coords is not None:
            low = name.lower()
            if any(k in low for k in ("anchor", "lock", "fixed", "good", "ok_")):
                raw_src.append(pt_coords)
                raw_dst.append(pt_coords)
            else:
                named_pts[name] = pt_coords

    # Match paired Point pins (e.g. A_raw / A_true, 1_before / 1_after, p1-from / p1-to)
    src_suf = ("_raw", "_before", "_from", "_src", "_old", "_map", "-raw", "-before", "-from", "-src", " raw", " before", " from")
    dst_suf = ("_true", "_after", "_to", "_dst", "_new", "_ground", "-true", "-after", "-to", "-dst", " true", " after", " to")

    stems_src, stems_dst = {}, {}
    for k, pt in named_pts.items():
        kl = k.lower().strip()
        matched = False
        for suf in src_suf:
            if kl.endswith(suf):
                stems_src[kl[: -len(suf)].strip()] = pt
                matched = True
                break
        if matched:
            continue
        for suf in dst_suf:
            if kl.endswith(suf):
                stems_dst[kl[: -len(suf)].strip()] = pt
                break

    for stem, s_pt in sorted(stems_src.items()):
        if stem in stems_dst:
            raw_src.append(s_pt)
            raw_dst.append(stems_dst[stem])

    if not raw_src:
        raise ValueError(
            f"No usable control vectors found in {pins_path}. "
            "Draw 2-point 'Add Path' lines (KML point -> true ground point) or paired '<name>_raw' & '<name>_true' Placemarks."
        )
    return np.array(raw_src, dtype=np.float64), np.array(raw_dst, dtype=np.float64)


def fit_topology_safe_warp(
    src_utm: np.ndarray,
    dxy_utm: np.ndarray,
    scope: str = "auto",
    radius_m: float | None = None,
):
    """
    Fits an infinitely smooth, topology-preserving Gaussian RBF field over a base shift:
      F(x) = base_shift + sum_i w_i * exp(-||x - p_i||^2 / (2 * sigma^2))
    Shared vertices across adjacent polygons map through F(x) identically -> 0 gaps, 0 overlaps.
    Never diverges outside the convex hull of pins.
    """
    n = len(src_utm)
    mags = np.hypot(dxy_utm[:, 0], dxy_utm[:, 1])
    has_anchors = bool(np.any(mags < 0.35))

    if scope == "global":
        base_shift = np.median(dxy_utm, axis=0) if not has_anchors else np.zeros(2, dtype=np.float64)
    elif scope == "local":
        base_shift = np.zeros(2, dtype=np.float64)
    else:  # auto
        if has_anchors or n == 1:
            base_shift = np.zeros(2, dtype=np.float64)
        else:
            base_shift = np.median(dxy_utm, axis=0)

    if radius_m is not None and radius_m > 10.0:
        sigma = float(radius_m)
    elif n >= 2:
        dmat = np.hypot(src_utm[:, 0:1] - src_utm[:, 0:1].T, src_utm[:, 1:2] - src_utm[:, 1:2].T)
        np.fill_diagonal(dmat, np.inf)
        nn = np.min(dmat, axis=1)
        sigma = float(np.clip(np.median(nn) * 1.35, 220.0, 850.0))
    else:
        sigma = 450.0

    diff = src_utm[:, None, :] - src_utm[None, :, :]
    r2 = np.sum(diff * diff, axis=2)
    K = np.exp(-r2 / (2.0 * sigma * sigma))
    K[np.diag_indices(n)] += 1e-3
    rhs = dxy_utm - base_shift[None, :]
    weights = np.linalg.solve(K, rhs)

    # Measure fit residual right at control points
    fitted_at_pins = base_shift[None, :] + K @ weights
    pin_err = float(np.max(np.hypot(fitted_at_pins[:, 0] - dxy_utm[:, 0], fitted_at_pins[:, 1] - dxy_utm[:, 1])))

    def _warp_ring(pts_utm: np.ndarray) -> np.ndarray:
        if len(pts_utm) == 0:
            return pts_utm
        d2 = np.sum((pts_utm[:, None, :] - src_utm[None, :, :]) ** 2, axis=2)
        Phi = np.exp(-d2 / (2.0 * sigma * sigma))
        return pts_utm + base_shift[None, :] + Phi @ weights

    meta = {
        "n_pins": int(n),
        "scope_used": scope,
        "base_shift_m": [round(float(base_shift[0]), 2), round(float(base_shift[1]), 2)],
        "sigma_m": round(sigma, 1),
        "max_pin_residual_m": round(pin_err, 4),
    }
    return _warp_ring, meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate one village's KML boundaries using Google Earth Path/Pin controls.")
    parser.add_argument("--village", required=True, help="English village name (e.g., Supa, Khamgalwadi, Shirshne)")
    parser.add_argument("--pins", required=True, help="Path to Google Earth .kml or .kmz containing control paths/pins")
    parser.add_argument("--scope", choices=["auto", "local", "global"], default="auto",
                        help="'local' moves only near pins (default for 1 pin or when anchors exist); 'global' shifts whole village too")
    parser.add_argument("--radius-m", type=float, default=None, help="Override RBF influence radius in meters (default: auto 220-850m)")
    parser.add_argument("--dry-run", action="store_true", help="Inspect pin fit metrics without overwriting outputs")
    parser.add_argument("--repackage", action="store_true", help="Rebuild Master KML/KMZ/GPKG and per-Gat folder right after calibration")
    args = parser.parse_args()

    gz_path = os.path.join(VILLAGES_DIR, f"{args.village}.json.gz")
    kml_path = os.path.join(VILLAGES_DIR, f"{args.village}.kml")
    if not os.path.exists(gz_path):
        raise FileNotFoundError(f"Village checkpoint not found: {gz_path}")

    src_ll, dst_ll = parse_google_earth_pins(args.pins)
    src_utm = utm_ring(src_ll)
    dst_utm = utm_ring(dst_ll)
    dxy_utm = dst_utm - src_utm

    warp_fn, warp_meta = fit_topology_safe_warp(src_utm, dxy_utm, scope=args.scope, radius_m=args.radius_m)
    mags = np.hypot(dxy_utm[:, 0], dxy_utm[:, 1])
    print(
        f"Pin Fit for {args.village}: pins={warp_meta['n_pins']} | "
        f"shift_range=[{mags.min():.1f}m, {mags.max():.1f}m] | base_shift={warp_meta['base_shift_m']}m | "
        f"sigma={warp_meta['sigma_m']}m | max_pin_residual={warp_meta['max_pin_residual_m']}m"
    )
    if args.dry_run:
        print("Dry-run requested: no files modified.")
        return

    with gzip.open(gz_path, "rt", encoding="utf-8") as gz:
        pkg = json.load(gz)
    audit = pkg["audit"]
    vcode = str(audit["village_code"])
    vname_mr = audit["village_mr"]

    _, sqlite_fields = load_village_fields(vcode)
    owners_by_gat = {f["gat_no"]: f["owners"] for f in sqlite_fields}

    records = []
    warped_utm_polys = []
    for ft in pkg["features"]:
        kind = ft["kind"]
        gat_no = str(ft["gat_no"])
        records.append({
            "kind": kind,
            "gat_no": gat_no,
            "owners": owners_by_gat.get(gat_no, []) if kind != "UNNUMBERED_WMS_PARCEL" else [],
            "recorded_area_ha": ft.get("recorded_area_ha"),
        })
        raw_rings_utm = [utm_ring(np.array(r, dtype=np.float64)) for r in ft["rings_ll"]]
        warped_utm_polys.append([warp_fn(r) for r in raw_rings_utm])

    extra_meta = {
        "wms_ok": audit.get("wms_ok"),
        "cov_before_pct": audit.get("cov_before_pct"),
        "cov_after_pct": audit.get("cov_after_pct"),
        "edge_match_raw": audit.get("edge_match_raw"),
        "edge_match_final": audit.get("edge_match_final"),
        "edge_gain_pct": audit.get("edge_gain_pct"),
        "tps_nodes": warp_meta["n_pins"],
        "global_shift_m": warp_meta["base_shift_m"],
        "runtime_sec": audit.get("runtime_sec", 0.0),
        "method": "AI_V2_PIN_CALIBRATED",
        "pin_calibration": warp_meta,
    }
    out_au = export_village_outputs(vname_mr, args.village, vcode, records, warped_utm_polys, kml_path, gz_path, extra_meta)
    print(f"Updated {args.village}: polys={out_au['total_exported_polygons']} | overlap={out_au['overlap_pct']:.4f}% | valid={out_au['all_valid']}")

    if args.repackage:
        py = sys.executable
        subprocess.run([py, os.path.join(AI_ROOT, "06_package_master_deliverables.py")], check=True)
        subprocess.run([py, os.path.join(AI_ROOT, "07_export_per_gat_kmls.py")], check=True)
    else:
        print("Tip: run 06_package_master_deliverables.py and 07_export_per_gat_kmls.py (or pass --repackage) when finished calibrating villages.")


if __name__ == "__main__":
    main()
