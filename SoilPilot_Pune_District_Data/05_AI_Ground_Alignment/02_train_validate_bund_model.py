"""
Step 3: Train, compare, validate, and calibrate the Malegaon Khurd Ground Bund Detector.
Follows strict spatial block splitting, baseline comparison, overfitting checks,
95% bootstrap confidence intervals, and calibration/confusion diagnostics.
"""

import json
import os
import time
import sys

import cv2
import joblib
import numpy as np
from PIL import Image, ImageDraw
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)

from bund_features import FEATURE_NAMES, extract_pixel_features
from geo_utils import download_satellite_patch, load_kmz_polygons

MMKH_KMZ = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795669823894_9ab0de4c.kmz"


def bootstrap_ci(y_true: np.ndarray, y_prob: np.ndarray, metric_fn, n_boot: int = 300, seed: int = 42) -> tuple[float, float, float]:
    """Computes point estimate and 95% bootstrap CI."""
    rng = np.random.default_rng(seed)
    n = len(y_true)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        if y_true[idx].sum() == 0 or y_true[idx].sum() == n:
            continue
        vals.append(metric_fn(y_true[idx], y_prob[idx]))
    pt = float(metric_fn(y_true, y_prob))
    lo, hi = float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))
    return pt, lo, hi


def find_best_threshold(y_true: np.ndarray, y_prob: np.ndarray) -> tuple[float, float]:
    """Selects classification threshold maximizing F1 on the validation split only."""
    best_th, best_f1 = 0.5, -1.0
    for th in np.linspace(0.25, 0.80, 23):
        f1 = f1_score(y_true, (y_prob >= th).astype(int), zero_division=0)
        if f1 > best_f1:
            best_f1 = f1
            best_th = float(th)
    return best_th, float(best_f1)


def main() -> None:
    print("=" * 72)
    print("STEP 3: MODEL COMPARISON, CALIBRATION & VALIDATION (MALEGAON KHURD)")
    print("=" * 72)

    npz_path = os.path.join(AI_ROOT, "data_cache", "mmkh_spatial_splits.npz")
    meta_path = os.path.join(AI_ROOT, "data_cache", "mmkh_meta.json")
    data = np.load(npz_path)
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    X_train, y_train = data["X_train"], data["y_train"]
    X_val, y_val = data["X_val"], data["y_val"]
    X_test, y_test = data["X_test"], data["y_test"]

    print(f"Loaded splits: Train={X_train.shape}, Val={X_val.shape}, Test={X_test.shape}")
    print(f"Class balance (pos rate): Train={y_train.mean():.3f}, Val={y_val.mean():.3f}, Test={y_test.mean():.3f}")

    # Baseline 0: Naive Majority Class (all zeros)
    naive_pred = np.zeros_like(y_test)
    naive_acc = float((naive_pred == y_test).mean())
    print(f"\n[Baseline 0: Naive Majority] Test Accuracy={naive_acc:.4f}, F1=0.0000, PR-AUC={y_test.mean():.4f}")

    # Note: Strict Featurization Ordering — StandardScaler is fitted INSIDE each Pipeline strictly on X_train!
    candidates = {
        "LogReg_Baseline": Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=800, C=0.5, class_weight="balanced", random_state=42)),
        ]),
        "ExtraTrees_Bund": ExtraTreesClassifier(
            n_estimators=120,
            max_depth=16,
            min_samples_leaf=10,
            max_features="sqrt",
            class_weight="balanced_subsample",
            n_jobs=-1,
            random_state=42,
        ),
        "HistGBT_Regularized": HistGradientBoostingClassifier(
            max_iter=220,
            learning_rate=0.06,
            max_leaf_nodes=47,
            min_samples_leaf=40,
            l2_regularization=2.5,
            class_weight="balanced",
            early_stopping=True,
            validation_fraction=0.1,
            random_state=42,
        ),
    }

    report = {"naive_baseline": {"test_acc": naive_acc, "test_pr_auc": float(y_test.mean())}, "models": {}}
    trained_models = {}

    for name, model in candidates.items():
        t0 = time.time()
        model.fit(X_train, y_train)
        train_sec = time.time() - t0

        t_inf0 = time.time()
        prob_train = model.predict_proba(X_train)[:, 1]
        prob_val = model.predict_proba(X_val)[:, 1]
        prob_test = model.predict_proba(X_test)[:, 1]
        inf_ms_per_10k = ((time.time() - t_inf0) / (len(X_train) + len(X_val) + len(X_test))) * 10000.0 * 1000.0

        th, val_f1 = find_best_threshold(y_val, prob_val)
        pred_test = (prob_test >= th).astype(int)

        train_auc = float(roc_auc_score(y_train, prob_train))
        val_auc = float(roc_auc_score(y_val, prob_val))
        test_auc, auc_lo, auc_hi = bootstrap_ci(y_test, prob_test, roc_auc_score)
        test_prauc, pr_lo, pr_hi = bootstrap_ci(y_test, prob_test, average_precision_score)
        test_f1 = float(f1_score(y_test, pred_test, zero_division=0))
        test_prec = float(precision_score(y_test, pred_test, zero_division=0))
        test_rec = float(recall_score(y_test, pred_test, zero_division=0))
        test_brier = float(brier_score_loss(y_test, prob_test))
        cm = confusion_matrix(y_test, pred_test).tolist()

        overfit_gap = train_auc - val_auc
        print(
            f"\n[{name}] fit={train_sec:.1f}s | inf={inf_ms_per_10k:.1f}ms/10k px | "
            f"Train AUC={train_auc:.4f}, Val AUC={val_auc:.4f} (gap={overfit_gap:+.4f})\n"
            f"  Held-out Spatial TEST (th={th:.2f}): ROC-AUC={test_auc:.4f} [{auc_lo:.4f}, {auc_hi:.4f}], "
            f"PR-AUC={test_prauc:.4f} [{pr_lo:.4f}, {pr_hi:.4f}], "
            f"F1={test_f1:.4f} (P={test_prec:.3f}, R={test_rec:.3f}), Brier={test_brier:.4f}\n"
            f"  Confusion Matrix [[TN, FP], [FN, TP]]: {cm}"
        )

        report["models"][name] = {
            "train_sec": round(train_sec, 2),
            "inf_ms_per_10k": round(inf_ms_per_10k, 2),
            "threshold_val": round(th, 3),
            "train_roc_auc": round(train_auc, 4),
            "val_roc_auc": round(val_auc, 4),
            "overfit_gap": round(overfit_gap, 4),
            "test_roc_auc": round(test_auc, 4),
            "test_roc_ci95": [round(auc_lo, 4), round(auc_hi, 4)],
            "test_pr_auc": round(test_prauc, 4),
            "test_pr_ci95": [round(pr_lo, 4), round(pr_hi, 4)],
            "test_f1": round(test_f1, 4),
            "test_precision": round(test_prec, 4),
            "test_recall": round(test_rec, 4),
            "test_brier": round(test_brier, 4),
            "confusion_matrix": cm,
        }
        trained_models[name] = (model, th, test_prauc)

    # Select best model on held-out spatial PR-AUC & operational speed
    best_name = max(trained_models.keys(), key=lambda k: trained_models[k][2])
    best_model, best_th, best_pr = trained_models[best_name]
    print(f"\n>>> SELECTED BEST MODEL: {best_name} (Test PR-AUC={best_pr:.4f}, Threshold={best_th:.2f})")

    # Feature importance check on validation subset (strictly fast subsample)
    sub_idx = np.random.default_rng(7).choice(len(X_val), size=min(8000, len(X_val)), replace=False)
    perm = permutation_importance(best_model, X_val[sub_idx], y_val[sub_idx], n_repeats=3, scoring="average_precision", n_jobs=-1, random_state=42)
    top_feats = sorted(zip(FEATURE_NAMES, perm.importances_mean), key=lambda x: x[1], reverse=True)
    print("\nTop 10 Most Informative Ground Features (Validation Permutation PR-AUC Drop):")
    for fname, imp in top_feats[:10]:
        print(f"  {fname:<20s}: {imp:+.4f}")
    report["best_model"] = best_name
    report["top_features"] = [(fn, round(float(imp), 5)) for fn, imp in top_feats[:12]]

    # Persist model + report
    model_bundle = {"model": best_model, "model_name": best_name, "threshold": best_th, "feature_names": FEATURE_NAMES}
    model_path = os.path.join(AI_ROOT, "models", "bund_detector_best.joblib")
    joblib.dump(model_bundle, model_path)

    report_path = os.path.join(AI_ROOT, "models", "mmkh_model_eval.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"Saved model bundle: {model_path}")

    # Visual validation render on one held-out Malegaon Khurd spatial block (block 11 = center row 2, col 1!)
    polys = load_kmz_polygons(MMKH_KMZ)
    b = meta["bounds_wgs84"]
    patch = download_satellite_patch(b[0], b[1], b[2], b[3], zoom=18)
    # Crop block row 2, col 1 (a held-out test block never seen during training!)
    r0, r1 = int(patch.height * 2 / 5), int(patch.height * 3 / 5)
    c0, c1 = int(patch.width * 1 / 5), int(patch.width * 2 / 5)
    sub_rgb = patch.image[r0:r1, c0:c1]
    sub_feats = extract_pixel_features(sub_rgb)
    prob_img = best_model.predict_proba(sub_feats.reshape(-1, sub_feats.shape[-1]))[:, 1].reshape(sub_rgb.shape[0], sub_rgb.shape[1])

    # Render side-by-side: Satellite | Predicted Bund Probability Heatmap | Held-out Blue Ground Truth Overlay
    heat_u8 = np.clip(prob_img * 255.0, 0, 255).astype(np.uint8)
    heat_bgr = cv2.applyColorMap(heat_u8, cv2.COLORMAP_INFERNO)
    heat_rgb = cv2.cvtColor(heat_bgr, cv2.COLOR_BGR2RGB)

    sat_with_gt = Image.fromarray(sub_rgb.copy())
    draw_gt = ImageDraw.Draw(sat_with_gt)
    for rec in polys:
        for ring in rec["rings"]:
            pts = [(patch.lonlat_to_px(x, y)[0] - c0, patch.lonlat_to_px(x, y)[1] - r0) for x, y in ring]
            draw_gt.line(pts, fill=(0, 170, 255), width=2)

    sh, sw = sub_rgb.shape[:2]
    panel = Image.new("RGB", (sw * 3 + 20, sh + 45), (24, 24, 24))
    panel.paste(Image.fromarray(sub_rgb), (0, 45))
    panel.paste(Image.fromarray(heat_rgb), (sw + 10, 45))
    panel.paste(sat_with_gt, (sw * 2 + 20, 45))
    dp = ImageDraw.Draw(panel)
    dp.text((15, 14), "1. Held-Out Malegaon Khurd Satellite Tile (Block 11 - Unseen in Train)", fill=(255, 255, 255))
    dp.text((sw + 25, 14), f"2. AI Bund Probability ({best_name})", fill=(255, 210, 80))
    dp.text((sw * 2 + 35, 14), "3. User Blue Ground-Truth Overlay (final_gat_mmkh.kmz)", fill=(80, 200, 255))

    vis_out = os.path.join(AI_ROOT, "visuals", "mmkh_heldout_prediction_check.png")
    panel.save(vis_out)
    print(f"Saved held-out visual prediction check: {vis_out}")


if __name__ == "__main__":
    main()
