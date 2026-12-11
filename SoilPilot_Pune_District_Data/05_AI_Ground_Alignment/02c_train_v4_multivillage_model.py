"""
V4 Step 1: Multi-Village Neural Bund Detector Trainer (pure NumPy/Adam, zero DLL risk).
Combines Malegaon Khurd gold ground-truth with high-confidence verified ground edges
across Baramati's diverse terrain regimes (irrigated Nira belt, dark black-cotton soil,
dry plateau murum, and urban MIDC) to train a higher-capacity 24 -> 96 -> 48 -> 1 MLP.
"""

import gzip
import json
import os
import sys
import time

import cv2
import numpy as np

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)

from bund_features import FEATURE_NAMES, extract_pixel_features  # noqa: E402
from geo_utils import download_satellite_patch, load_kmz_polygons  # noqa: E402

MMKH_KMZ = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795669823894_9ab0de4c.kmz"
VILLAGES_DIR = os.path.join(AI_ROOT, "outputs", "baramati_117_villages")
OUT_NPZ = os.path.join(AI_ROOT, "models", "bund_detector_v4_numpy.npz")
OUT_EVAL = os.path.join(AI_ROOT, "models", "v4_model_eval.json")


def roc_auc_np(y_true: np.ndarray, y_score: np.ndarray) -> float:
    order = np.argsort(y_score)
    y_sorted = y_true[order]
    n_pos = int(y_true.sum())
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    ranks = np.arange(1, len(y_true) + 1, dtype=np.float64)
    return float((ranks[y_sorted == 1].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


def pr_auc_np(y_true: np.ndarray, y_score: np.ndarray) -> float:
    order = np.argsort(-y_score)
    y_sorted = y_true[order]
    tp = np.cumsum(y_sorted == 1)
    prec = tp / np.arange(1, len(y_true) + 1, dtype=np.float64)
    return float(prec[y_sorted == 1].sum() / max(int(y_true.sum()), 1))


def f1_prec_rec(y_true: np.ndarray, pred: np.ndarray) -> tuple[float, float, float]:
    tp = int(((y_true == 1) & (pred == 1)).sum())
    fp = int(((y_true == 0) & (pred == 1)).sum())
    fn = int(((y_true == 1) & (pred == 0)).sum())
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    f1 = 2 * prec * rec / max(prec + rec, 1e-9)
    return f1, prec, rec


def sample_village(
    rings_list: list[list[list[tuple[float, float]]]],
    is_gold: bool,
    n_pos_target: int,
    n_neg_target: int,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    all_lons = [pt[0] for rings in rings_list for r in rings for pt in r]
    all_lats = [pt[1] for rings in rings_list for r in rings for pt in r]
    pad = 0.0012
    patch = download_satellite_patch(min(all_lons) - pad, min(all_lats) - pad, max(all_lons) + pad, max(all_lats) + pad, zoom=18)

    interior = np.zeros((patch.height, patch.width), dtype=np.uint8)
    border = np.zeros((patch.height, patch.width), dtype=np.uint8)
    for rings in rings_list:
        for r in rings:
            pts = np.array([patch.lonlat_to_px(x, y) for x, y in r], dtype=np.int32)
            cv2.fillPoly(interior, [pts], 1)
            cv2.polylines(border, [pts], isClosed=True, color=1, thickness=1)

    dist = cv2.distanceTransform(1 - border, cv2.DIST_L2, 5)
    valid = cv2.dilate(interior, np.ones((7, 7), np.uint8)) > 0

    feats = extract_pixel_features(patch.image)
    # Structural wall proxy (glab = idx 12, g1 = idx 8) to filter self-training noise on non-gold villages
    edge_strength = np.hypot(feats[:, :, 8], 0.85 * feats[:, :, 12])

    if is_gold:
        pos_mask = valid & (dist <= 2.2)
        neg_mask = valid & (dist > 7.5)
    else:
        # Only take crisp visually corroborated edges & clean interior pixels
        pos_mask = valid & (dist <= 2.0) & (edge_strength >= 0.075)
        neg_mask = valid & (dist > 10.0) & (edge_strength <= 0.055)

    by = (np.arange(patch.height)[:, None] * 5) // patch.height
    bx = (np.arange(patch.width)[None, :] * 5) // patch.width
    blk = by * 5 + bx

    py, px = np.where(pos_mask)
    ny, nx = np.where(neg_mask)
    if len(py) > n_pos_target:
        sel = rng.choice(len(py), size=n_pos_target, replace=False)
        py, px = py[sel], px[sel]
    if len(ny) > n_neg_target:
        sel = rng.choice(len(ny), size=n_neg_target, replace=False)
        ny, nx = ny[sel], nx[sel]

    X = np.vstack([feats[py, px], feats[ny, nx]]).astype(np.float32)
    y = np.concatenate([np.ones(len(py), dtype=np.float32), np.zeros(len(ny), dtype=np.float32)])
    b = np.concatenate([blk[py, px], blk[ny, nx]])
    return X, y, b


def main() -> None:
    t0 = time.time()
    rng = np.random.default_rng(2026)
    print("=" * 72, flush=True)
    print("TRAINING V4 MULTI-VILLAGE BUND DETECTOR (24 -> 96 -> 48 -> 1)", flush=True)
    print("=" * 72, flush=True)

    # 1. Gold Malegaon Khurd
    mmkh_polys = load_kmz_polygons(MMKH_KMZ)
    X_mmkh, y_mmkh, b_mmkh = sample_village([p["rings"] for p in mmkh_polys], True, 180_000, 320_000, rng)
    print(f"  [Gold] Malegaon_Khurd: pos={int(y_mmkh.sum()):,}, neg={int((1-y_mmkh).sum()):,}", flush=True)

    X_all, y_all, split_all = [X_mmkh], [y_mmkh], [b_mmkh]
    val_blocks = {1, 9, 13, 19, 23}
    test_blocks = {3, 7, 11, 17, 21}

    # 2. Diverse V3 terrain villages (irrigated river, black-cotton, flat cropland, dry plateau, urban)
    for vn in ["Korhale_Khurd", "Karanjepul", "Shiravali", "Anjangaon", "Rui"]:
        gz_p = os.path.join(VILLAGES_DIR, f"{vn}.json.gz")
        with gzip.open(gz_p, "rt", encoding="utf-8") as f:
            feats_v = json.load(f)["features"]
        rings_v = [[[(pt[0], pt[1]) for pt in r] for r in ft["rings_ll"]] for ft in feats_v]
        Xv, yv, bv = sample_village(rings_v, False, 55_000, 100_000, rng)
        print(f"  [V3]   {vn:15s}: pos={int(yv.sum()):,}, neg={int((1-yv).sum()):,}", flush=True)
        X_all.append(Xv)
        y_all.append(yv)
        split_all.append(bv)

    X = np.vstack(X_all)
    y = np.concatenate(y_all)
    blk = np.concatenate(split_all)

    is_test = np.isin(blk, list(test_blocks))
    is_val = np.isin(blk, list(val_blocks))
    is_train = (~is_test) & (~is_val)

    X_tr, y_tr = X[is_train], y[is_train]
    X_val, y_val = X[is_val], y[is_val]
    X_te, y_te = X[is_test], y[is_test]
    print(f"\nDataset splits: train={len(X_tr):,}, val={len(X_val):,}, test={len(X_te):,}", flush=True)

    mean = X_tr.mean(axis=0).astype(np.float32)
    scale = np.maximum(X_tr.std(axis=0), 1e-6).astype(np.float32)
    X_tr_s = (X_tr - mean) / scale
    X_val_s = (X_val - mean) / scale
    X_te_s = (X_te - mean) / scale

    in_dim, h1_dim, h2_dim = X_tr_s.shape[1], 96, 48
    W1 = rng.normal(0, np.sqrt(2.0 / in_dim), (in_dim, h1_dim)).astype(np.float32)
    b1 = np.zeros(h1_dim, dtype=np.float32)
    W2 = rng.normal(0, np.sqrt(2.0 / h1_dim), (h1_dim, h2_dim)).astype(np.float32)
    b2 = np.zeros(h2_dim, dtype=np.float32)
    W3 = rng.normal(0, np.sqrt(2.0 / h2_dim), (h2_dim, 1)).astype(np.float32)
    b3 = np.zeros(1, dtype=np.float32)

    params = [W1, b1, W2, b2, W3, b3]
    m_adam = [np.zeros_like(p) for p in params]
    v_adam = [np.zeros_like(p) for p in params]

    pos_weight = 1.9
    base_lr, wd, batch, epochs = 2.2e-3, 1.8e-4, 4096, 32
    step = 0
    best_val_pr = -1.0
    best_weights = None

    def forward(xb):
        a1 = np.maximum(0.0, xb @ params[0] + params[1])
        a2 = np.maximum(0.0, a1 @ params[2] + params[3])
        logits = np.clip((a2 @ params[4] + params[5]).ravel(), -20.0, 20.0)
        probs = 1.0 / (1.0 + np.exp(-logits))
        return a1, a2, probs

    for ep in range(1, epochs + 1):
        lr = base_lr * (0.2 + 0.8 * 0.5 * (1.0 + np.cos(np.pi * (ep - 1) / epochs)))
        perm = rng.permutation(len(X_tr_s))
        for s in range(0, len(X_tr_s), batch):
            idx = perm[s : s + batch]
            xb, yb = X_tr_s[idx], y_tr[idx]
            a1, a2, probs = forward(xb)
            w_sample = np.where(yb > 0.5, pos_weight, 1.0).astype(np.float32)
            dlogits = ((probs - yb) * w_sample / len(xb)).reshape(-1, 1)

            gW3 = a2.T @ dlogits + wd * params[4]
            gb3 = dlogits.sum(axis=0)
            da2 = dlogits @ params[4].T
            dz2 = da2 * (a2 > 0)
            gW2 = a1.T @ dz2 + wd * params[2]
            gb2 = dz2.sum(axis=0)
            da1 = dz2 @ params[2].T
            dz1 = da1 * (a1 > 0)
            gW1 = xb.T @ dz1 + wd * params[0]
            gb1 = dz1.sum(axis=0)

            step += 1
            for pi, g in enumerate([gW1, gb1, gW2, gb2, gW3, gb3]):
                m_adam[pi] = 0.9 * m_adam[pi] + 0.1 * g
                v_adam[pi] = 0.999 * v_adam[pi] + 0.001 * (g * g)
                mh = m_adam[pi] / (1.0 - 0.9 ** step)
                vh = v_adam[pi] / (1.0 - 0.999 ** step)
                params[pi] -= lr * mh / (np.sqrt(vh) + 1e-8)

        _, _, vp = forward(X_val_s)
        v_pr = pr_auc_np(y_val, vp)
        v_roc = roc_auc_np(y_val, vp)
        if v_pr > best_val_pr:
            best_val_pr = v_pr
            best_weights = [p.copy() for p in params]
        if ep in (1, 8, 16, 24, 32):
            print(f"  Epoch {ep:2d}/{epochs}: val ROC-AUC={v_roc:.4f}, PR-AUC={v_pr:.4f}", flush=True)

    params = best_weights
    _, _, tp = forward(X_te_s)
    t_roc = roc_auc_np(y_te, tp)
    t_pr = pr_auc_np(y_te, tp)
    t_f1, t_prec, t_rec = f1_prec_rec(y_te, (tp >= 0.5).astype(np.int32))

    # Also evaluate specifically on Malegaon_Khurd spatial test split
    mmkh_te_mask = is_test[:len(X_mmkh)]
    X_mmkh_te_s = (X_mmkh[mmkh_te_mask] - mean) / scale
    _, _, mp = forward(X_mmkh_te_s)
    m_roc = roc_auc_np(y_mmkh[mmkh_te_mask], mp)
    m_pr = pr_auc_np(y_mmkh[mmkh_te_mask], mp)

    np.savez(
        OUT_NPZ,
        mean=mean, scale=scale,
        W1=params[0], b1=params[1],
        W2=params[2], b2=params[3],
        W3=params[4], b3=params[5],
        feature_names=np.array(FEATURE_NAMES),
    )
    metrics = {
        "train_rows": int(len(X_tr)),
        "val_rows": int(len(X_val)),
        "test_rows": int(len(X_te)),
        "multi_test_roc_auc": round(t_roc, 4),
        "multi_test_pr_auc": round(t_pr, 4),
        "multi_test_f1": round(t_f1, 4),
        "mmkh_gold_test_roc_auc": round(m_roc, 4),
        "mmkh_gold_test_pr_auc": round(m_pr, 4),
        "runtime_sec": round(time.time() - t0, 1),
    }
    with open(OUT_EVAL, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    print(f"\nSaved V4 weights: {OUT_NPZ}")
    print("Eval metrics:", metrics, flush=True)


if __name__ == "__main__":
    main()
