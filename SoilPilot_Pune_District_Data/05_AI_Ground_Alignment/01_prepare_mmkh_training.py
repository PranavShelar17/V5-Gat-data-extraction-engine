"""
Step 2: Build labeled ground-truth training & spatial-holdout datasets
from Malegaon Khurd (final_gat_mmkh.kmz) + Zoom-18 Google Satellite mosaic.
"""

import json
import os
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)

from bund_features import FEATURE_NAMES, extract_pixel_features
from geo_utils import download_satellite_patch, load_kmz_polygons

MMKH_KMZ = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795669823894_9ab0de4c.kmz"


def main() -> None:
    print("=" * 72)
    print("STEP 2: PREPARING MALEGAON KHURD GROUND-TRUTH TRAINING DATA")
    print("=" * 72)

    polys = load_kmz_polygons(MMKH_KMZ)
    named_count = sum(1 for p in polys if p["name"])
    unnamed_count = sum(1 for p in polys if not p["name"])
    print(f"Loaded {len(polys)} polygons from KMZ ({named_count} named, {unnamed_count} unnamed).")

    all_lons = [pt[0] for p in polys for r in p["rings"] for pt in r]
    all_lats = [pt[1] for p in polys for r in p["rings"] for pt in r]
    pad = 0.001
    min_lon, max_lon = min(all_lons) - pad, max(all_lons) + pad
    min_lat, max_lat = min(all_lats) - pad, max(all_lats) + pad

    print(f"Fetching Zoom-18 satellite mosaic for [{min_lon:.4f}..{max_lon:.4f}], [{min_lat:.4f}..{max_lat:.4f}]...")
    patch = download_satellite_patch(min_lon, min_lat, max_lon, max_lat, zoom=18)
    print(f"Mosaic dimensions: {patch.width}x{patch.height} px (~{patch.meters_per_pixel:.3f} m/px)")

    # Rasterize interior mask & crisp 1-px boundary mask
    interior_mask = np.zeros((patch.height, patch.width), dtype=np.uint8)
    named_interior = np.zeros((patch.height, patch.width), dtype=np.uint8)
    border_line = np.zeros((patch.height, patch.width), dtype=np.uint8)

    for rec in polys:
        for ring in rec["rings"]:
            pts = np.array([patch.lonlat_to_px(x, y) for x, y in ring], dtype=np.int32)
            cv2.fillPoly(interior_mask, [pts], 1)
            if rec["name"]:
                cv2.fillPoly(named_interior, [pts], 1)
            cv2.polylines(border_line, [pts], isClosed=True, color=1, thickness=1)

    # Save visual overlay crop around the central canal/plots to verify alignment before training
    vis = Image.fromarray(patch.image.copy())
    draw = ImageDraw.Draw(vis)
    for rec in polys:
        color = (0, 140, 255) if rec["name"] else (255, 80, 80)
        for ring in rec["rings"]:
            pts_px = [patch.lonlat_to_px(x, y) for x, y in ring]
            draw.line(pts_px, fill=color, width=2)
    vis_crop = vis.crop((int(patch.width * 0.25), int(patch.height * 0.25), int(patch.width * 0.75), int(patch.height * 0.75)))
    vis_path = os.path.join(AI_ROOT, "visuals", "mmkh_ground_truth_verify.png")
    vis_crop.save(vis_path)
    print(f"Saved MMKH alignment visual check: {vis_path}")

    # Distance to nearest boundary line
    dist_to_border = cv2.distanceTransform(1 - border_line, cv2.DIST_L2, 5)
    # Dilate interior lightly so outer perimeter borders of village aren't dropped
    valid_domain = cv2.dilate(interior_mask, np.ones((7, 7), np.uint8))

    # Labels:
    # 1 = true ground bund (within <= 2.2 px ~ 1.3m of manual blue line)
    # 0 = true interior plot pixel (> 7.0 px ~ 4.2m from any boundary, inside valid polygons)
    # -1 = ignore buffer (2.2..7.0 px) or outside Malegaon Khurd
    y_map = np.full((patch.height, patch.width), -1, dtype=np.int8)
    y_map[(valid_domain == 1) & (dist_to_border > 7.0)] = 0
    y_map[(valid_domain == 1) & (dist_to_border <= 2.2)] = 1

    pos_px = int((y_map == 1).sum())
    neg_px = int((y_map == 0).sum())
    print(f"Label stats: positive boundary px={pos_px:,}, negative interior px={neg_px:,}")

    # Spatial 5x5 block assignment to guarantee zero data leakage between train/val/test
    block_rows, block_cols = 5, 5
    by = (np.arange(patch.height)[:, None] * block_rows) // patch.height
    bx = (np.arange(patch.width)[None, :] * block_cols) // patch.width
    block_id = by * block_cols + bx  # 0..24

    # Checkerboard / striped spatial split across all regions (North/South/East/West coverage in every split)
    test_blocks = {3, 7, 11, 17, 21}   # 5 spatial blocks (20%)
    val_blocks = {1, 9, 13, 19, 23}    # 5 spatial blocks (20%)
    train_blocks = set(range(25)) - test_blocks - val_blocks  # 15 blocks (60%)

    print("Extracting 24 multi-scale spectral/structural/ridge features on Zoom-18 mosaic...")
    feats = extract_pixel_features(patch.image)
    print(f"Extracted features tensor shape: {feats.shape}")

    # Balanced stratified spatial sampling per split (keep dataset crisp, ~200k samples total)
    rng = np.random.default_rng(42)

    def sample_split(blocks: set[int], max_per_class: int) -> tuple[np.ndarray, np.ndarray]:
        in_split = np.isin(block_id, list(blocks))
        pos_idx = np.flatnonzero(in_split & (y_map == 1))
        neg_idx = np.flatnonzero(in_split & (y_map == 0))
        n_pos = min(len(pos_idx), max_per_class)
        # Keep realistic hard-negative ratio 2:1 (negatives vs positives)
        n_neg = min(len(neg_idx), n_pos * 2)
        sel_pos = rng.choice(pos_idx, size=n_pos, replace=False)
        sel_neg = rng.choice(neg_idx, size=n_neg, replace=False)

        flat_feats = feats.reshape(-1, feats.shape[-1])
        X = np.vstack([flat_feats[sel_pos], flat_feats[sel_neg]])
        y = np.concatenate([np.ones(n_pos, dtype=np.int8), np.zeros(n_neg, dtype=np.int8)])
        perm = rng.permutation(len(y))
        return X[perm], y[perm]

    X_train, y_train = sample_split(train_blocks, 45000)
    X_val, y_val = sample_split(val_blocks, 15000)
    X_test, y_test = sample_split(test_blocks, 15000)

    # Check NaNs / Infs cleanly
    for name, arr in [("X_train", X_train), ("X_val", X_val), ("X_test", X_test)]:
        bad = np.isnan(arr).sum() + np.isinf(arr).sum()
        if bad > 0:
            raise ValueError(f"{name} has {bad} NaN/Inf values!")

    out_npz = os.path.join(AI_ROOT, "data_cache", "mmkh_spatial_splits.npz")
    np.savez_compressed(
        out_npz,
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        X_test=X_test,
        y_test=y_test,
        feature_names=np.array(FEATURE_NAMES),
    )

    meta = {
        "mosaic_shape": [int(patch.height), int(patch.width)],
        "bounds_wgs84": [min_lon, min_lat, max_lon, max_lat],
        "tile_bounds_wgs84": [patch.tl_lon, patch.br_lat, patch.br_lon, patch.tl_lat],
        "meters_per_pixel": float(patch.meters_per_pixel),
        "train_shape": list(X_train.shape),
        "val_shape": list(X_val.shape),
        "test_shape": list(X_test.shape),
        "train_pos": int(y_train.sum()),
        "val_pos": int(y_val.sum()),
        "test_pos": int(y_test.sum()),
        "test_blocks": sorted(test_blocks),
        "val_blocks": sorted(val_blocks),
    }
    meta_path = os.path.join(AI_ROOT, "data_cache", "mmkh_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    print(f"Saved spatial split dataset to: {out_npz}")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
