"""
SoilPilot V6 — Single-Village Runner (Stages 1–6).
Runs V6 end-to-end on one village cleanly (starting with Pinglewasti) without touching
production 117-village files, and exports an Original vs. V6 Comparison KML + audit report.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from xml.sax.saxutils import escape as xml_escape

import numpy as np
from shapely.geometry import Polygon

AI_ROOT = r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)
sys.path.insert(0, r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data")

from alignment_core import (
    build_village_roi_mask,
    create_bhunaksha_session,
    lonlat_ring,
    recover_missing_wms_polygons,
)
from baramati_village_mapping import BARAMATI_VILLAGE_NAMES
from bund_features import predict_v3_fields_numpy
from geo_utils import download_satellite_patch, load_village_fields
from v5_pipeline import _load_bfs_and_adj
from v5_validation import _count_interior_gaps, _count_overlaps
from v6_alignment_solver import stage6_align_planar_graph
from v6_ground_anchors import compute_macro_corridor_anchors, fetch_road_overlay_lines_utm
from v6_multidate_edges import (
    build_multidate_persistent_fields,
    download_esri_patch_matching,
    resample_patch_to_target,
)
from v6_planar_graph import build_raw_planar_graph, graph_to_utm_polygons


def run_v6_single_village(vname_en: str = "Pinglewasti") -> dict:
    t0 = time.time()
    vcode = [k for k, v in BARAMATI_VILLAGE_NAMES.items() if v == vname_en][0]
    _, sqlite_fields = load_village_fields(vcode)
    order, _ = _load_bfs_and_adj()
    giscode = [item[2] for item in order if item[0] == vcode][0]

    # Stage 1a: Recover missing WMS corridors/splits
    session = create_bhunaksha_session()
    recovered_wms, wms_stats = recover_missing_wms_polygons(session, giscode, vcode, sqlite_fields)

    records = []
    for f in sqlite_fields:
        records.append({
            "kind": "SQLITE_GAT",
            "gat_no": f["gat_no"],
            "recorded_area_ha": f["recorded_area_ha"],
            "owners": f["owners"],
            "rings": f["rings"],
        })
    for idx, rec in enumerate(recovered_wms, start=1):
        mgat = rec.get("matched_gat")
        records.append({
            "kind": rec["kind"],
            "gat_no": mgat if mgat else f"Road/Public #{idx}",
            "recorded_area_ha": None,
            "owners": [],
            "rings": rec["rings"],
        })

    # Stage 1b: Node everything once in raw space -> Shared-Arc Planar Graph
    graph = build_raw_planar_graph(records, snap_wms_tol_m=4.5, vertex_tol_m=0.25)
    orig_utm, recs = graph_to_utm_polygons(graph)

    all_lons = [p[0] for r in records for ring in r["rings"] for p in ring]
    all_lats = [p[1] for r in records for ring in r["rings"] for p in ring]
    pad = 0.0028
    span_m = max((max(all_lons) - min(all_lons)) * 104000.0, (max(all_lats) - min(all_lats)) * 111000.0)
    use_zoom = 19 if span_m <= 4200.0 else 18

    # Stage 2: Macro road-overlay anchors (ESRI World Transportation)
    roads_data = fetch_road_overlay_lines_utm(
        min(all_lons) - pad, min(all_lats) - pad, max(all_lons) + pad, max(all_lats) + pad, zoom=17
    )
    macro_res = compute_macro_corridor_anchors(graph, roads_data)

    # Stage 3: Multi-Date Imagery (Google Satellite + ESRI World Imagery z<=18) + ExG/Shadow Masking
    g_patch = download_satellite_patch(min(all_lons) - pad, min(all_lats) - pad, max(all_lons) + pad, max(all_lats) + pad, zoom=use_zoom)
    e_patch = download_esri_patch_matching(min(all_lons) - pad, min(all_lats) - pad, max(all_lons) + pad, max(all_lats) + pad, zoom=min(use_zoom, 18))
    esri_aligned_rgb = resample_patch_to_target(e_patch, g_patch)
    e_patch.image = None
    roi_mask = build_village_roi_mask(orig_utm, g_patch, buffer_m=240.0)
    pb_v4, cw_v4, c_int, c_wat = predict_v3_fields_numpy(
        g_patch.image, os.path.join(AI_ROOT, "models", "bund_detector_v4_numpy.npz"), roi_mask=roi_mask
    )
    pb_v6, cw_v6, md_stats = build_multidate_persistent_fields(
        g_patch.image, esri_aligned_rgb, pb_v4, cw_v4, roi_mask=roi_mask
    )
    g_patch.image = None
    del esri_aligned_rgb

    # Stage 4: Vertex-graph solver (no hardcoded prior, decoupled narrow-strip clamp, 1.35x junctions, Huber spring)
    solve_res = stage6_align_planar_graph(
        graph, pb_v6, cw_v6, c_int, c_wat, g_patch,
        macro_coarse_shift=macro_res["coarse_shift"],
    )

    corr_utm, _ = graph_to_utm_polygons(graph)
    orig_sh = [Polygon(r[0], r[1:] if len(r) > 1 else None) for r in orig_utm]
    corr_sh = [Polygon(r[0], r[1:] if len(r) > 1 else None) for r in corr_utm]

    orig_area = sum(p.area for p in orig_sh)
    corr_area = sum(p.area for p in corr_sh)
    area_chg_pct = (corr_area - orig_area) / orig_area * 100.0 if orig_area > 0 else 0.0
    ovl = _count_overlaps(corr_sh)
    gaps = _count_interior_gaps(corr_sh)
    all_valid = all(p.is_valid and not p.is_empty for p in corr_sh)

    # Export Original vs V6 Comparison KML in v6_single_village_review/<Village>/
    out_dir = os.path.join(AI_ROOT, "outputs", "v6_single_village_review", vname_en)
    os.makedirs(out_dir, exist_ok=True)

    def _to_pms(polys, style_map):
        pms = []
        for rings, rec in zip(polys, recs):
            if not rings or len(rings[0]) < 4:
                continue
            ext_ll = lonlat_ring(rings[0])
            cs = " ".join(f"{p[0]:.7f},{p[1]:.7f},0" for p in ext_ll)
            st = style_map.get(rec["kind"], style_map["SQLITE_GAT"])
            pms.append(
                f"<Placemark><name>{xml_escape(str(rec['gat_no']))}</name><styleUrl>#{st}</styleUrl>"
                f"<Polygon><tessellate>1</tessellate><outerBoundaryIs><LinearRing><coordinates>{cs}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>"
            )
        return "\n".join(pms)

    styles = """<Style id="origRed"><LineStyle><color>ff0000ff</color><width>2.0</width></LineStyle><PolyStyle><fill>0</fill><outline>1</outline></PolyStyle></Style>
<Style id="v6Green"><LineStyle><color>ff00ff00</color><width>2.4</width></LineStyle><PolyStyle><fill>0</fill><outline>1</outline></PolyStyle></Style>
<Style id="v6Cyan"><LineStyle><color>ffffff00</color><width>2.0</width></LineStyle><PolyStyle><fill>0</fill><outline>1</outline></PolyStyle></Style>"""

    orig_pms = _to_pms(orig_utm, {"SQLITE_GAT": "origRed", "SPLIT_GAT_RECOVERED": "origRed", "UNNUMBERED_WMS_PARCEL": "origRed"})
    v6_pms = _to_pms(corr_utm, {"SQLITE_GAT": "v6Green", "SPLIT_GAT_RECOVERED": "v6Green", "UNNUMBERED_WMS_PARCEL": "v6Cyan"})

    comp_kml = os.path.join(out_dir, f"{vname_en}_Original_vs_V6_Comparison.kml")
    v6_kml = os.path.join(out_dir, f"{vname_en}_V6_Aligned.kml")
    with open(v6_kml, "w", encoding="utf-8") as f:
        f.write(f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>{vname_en} V6 Aligned</name>{styles}{v6_pms}</Document></kml>')
    with open(comp_kml, "w", encoding="utf-8") as f:
        f.write(f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>{vname_en} Original vs V6</name>{styles}<Folder><name>1. Original BhuNaksha (Red)</name>{orig_pms}</Folder><Folder><name>2. V6 Planar Multi-Date Aligned (Green=Gat, Cyan=Road/Public)</name>{v6_pms}</Folder></Document></kml>')

    summary = {
        "village": vname_en,
        "vcode": vcode,
        "zoom": use_zoom,
        "planar_vertices": len(graph.vertices),
        "planar_junctions": int(graph.junction_mask.sum()),
        "faces": len(graph.faces),
        "wms_coverage": f"{wms_stats.get('cov_before_pct')}%->{wms_stats.get('cov_after_pct')}%",
        "macro_road_lines": macro_res["osm_lines_count"],
        "macro_coarse_shift": macro_res["coarse_shift"],
        "multidate_stats": md_stats,
        "solve_res": solve_res,
        "all_valid": all_valid,
        "overlaps": ovl,
        "interior_gaps": gaps,
        "area_change_pct": round(area_chg_pct, 3),
        "runtime_sec": round(time.time() - t0, 1),
        "comparison_kml": comp_kml,
    }
    with open(os.path.join(out_dir, f"{vname_en}_V6_Audit.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2), flush=True)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--village", default="Pinglewasti")
    args = parser.parse_args()
    run_v6_single_village(args.village)
