"""
Trains and validates a pure NumPy/SciPy 2-hidden-layer Neural MLP Ground Bund Detector
on the exact same Malegaon Khurd spatial block splits (no sklearn runtime DLL dependencies).
"""

import json
import os
import time

import numpy as np

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"


def roc_auc_np(y_true: np.ndarray, y_score: np.ndarray) -> float:
    order = np.argsort(y_score)
    y_sorted = y_true[order]
    n_pos = int(y_true.sum())
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    ranks = np.arange(1, len(y_true) + 1, dtype=np.float64)
    pos_rank_sum = float(ranks[y_sorted == 1].sum())
    return (pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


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


def main() -> None:
    print("=" * 72)
    print("TRAINING PURE NUMPY NEURAL BUND DETECTOR (ZERO SKLEARN DLLS)")
    print("=" * 72)

    data = np.load(os.path.join(AI_ROOT, "data_cache", "mmkh_spatial_splits.npz"))
    X_tr, y_tr = data["X_train"].astype(np.float32), data["y_train"].astype(np.float32)
    X_val, y_val = data["X_val"].astype(np.float32), data["y_val"].astype(np.float32)
    X_te, y_te = data["X_test"].astype(np.float32), data["y_test"].astype(np.float32)

    # Strict featurization ordering: fit scaler strictly on X_train ONLY!
    mean = X_tr.mean(axis=0)
    scale = np.maximum(X_tr.std(axis=0), 1e-6)
    X_tr_s = (X_tr - mean) / scale
    X_val_s = (X_val - mean) / scale
    X_te_s = (X_te - mean) / scale

    rng = np.random.default_rng(42)
    in_dim, h1_dim, h2_dim = X_tr_s.shape[1], 64, 32

    W1 = (rng.normal(0, np.sqrt(2.0 / in_dim), (in_dim, h1_dim))).astype(np.float32)
    b1 = np.zeros(h1_dim, dtype=np.float32)
    W2 = (rng.normal(0, np.sqrt(2.0 / h1_dim), (h1_dim, h2_dim))).astype(np.float32)
    b2 = np.zeros(h2_dim, dtype=np.float32)
    W3 = (rng.normal(0, np.sqrt(2.0 / h2_dim), (h2_dim, 1))).astype(np.float32)
    b3 = np.zeros(1, dtype=np.float32)

    params = [W1, b1, W2, b2, W3, b3]
    m_adam = [np.zeros_like(p) for p in params]
    v_adam = [np.zeros_like(p) for p in params]

    pos_weight = float((len(y_tr) - y_tr.sum()) / max(y_tr.sum(), 1.0))  # ~2.0 balance weight
    lr = 2e-3
    wd = 2e-4
    batch = 2048
    epochs = 28
    step = 0

    best_val_pr = -1.0
    best_weights = None

    def forward(xb):
        z1 = xb @ params[0] + params[1]
        a1 = np.maximum(0.0, z1)
        z2 = a1 @ params[2] + params[3]
        a2 = np.maximum(0.0, z2)
        logits = np.clip((a2 @ params[4] + params[5]).ravel(), -20.0, 20.0)
        probs = 1.0 / (1.0 + np.exp(-logits))
        return a1, a2, probs

    t0 = time.time()
    for ep in range(1, epochs + 1):
        perm = rng.permutation(len(X_tr_s))
        for s in range(0, len(X_tr_s), batch):
            idx = perm[s : s + batch]
            xb, yb = X_tr_s[idx], y_tr[idx]
            a1, a2, p = forward(xb)

            # Balanced BCE gradient
            w_samp = np.where(yb > 0.5, pos_weight, 1.0).astype(np.float32)
            dlog = (w_samp * (p - yb) / len(xb))[:, None]

            gW3 = a2.T @ dlog + wd * params[4]
            gb3 = dlog.sum(axis=0)
            da2 = dlog @ params[4].T
            dz2 = da2 * (a2 > 0)

            gW2 = a1.T @ dz2 + wd * params[2]
            gb2 = dz2.sum(axis=0)
            da1 = dz2 @ params[2].T
            dz1 = da1 * (a1 > 0)

            gW1 = xb.T @ dz1 + wd * params[0]
            gb1 = dz1.sum(axis=0)

            grads = [gW1, gb1, gW2, gb2, gW3, gb3]
            step += 1
            for k in range(len(params)):
                m_adam[k] = 0.9 * m_adam[k] + 0.1 * grads[k]
                v_adam[k] = 0.999 * v_adam[k] + 0.001 * (grads[k] ** 2)
                m_hat = m_adam[k] / (1.0 - 0.9 ** step)
                v_hat = v_adam[k] / (1.0 - 0.999 ** step)
                params[k] -= lr * m_hat / (np.sqrt(v_hat) + 1e-8)

        _, _, pv = forward(X_val_s)
        val_auc = roc_auc_np(y_val, pv)
        val_pr = pr_auc_np(y_val, pv)
        if val_pr > best_val_pr:
            best_val_pr = val_pr
            best_weights = [p.copy() for p in params]
        if ep in (1, 10, 20, epochs):
            print(f"  Epoch {ep:2d}/{epochs}: Val ROC-AUC={val_auc:.4f}, Val PR-AUC={val_pr:.4f}")

    # Restore best early-stopped weights & score held-out spatial test split
    for k in range(len(params)):
        params[k] = best_weights[k]
    _, _, p_tr = forward(X_tr_s)
    _, _, p_va = forward(X_val_s)
    _, _, p_te = forward(X_te_s)

    # Pick optimal F1 threshold strictly on validation
    best_th, best_vf1 = 0.5, -1.0
    for th in np.linspace(0.30, 0.75, 19):
        f1v, _, _ = f1_prec_rec(y_val, (p_va >= th).astype(int))
        if f1v > best_vf1:
            best_vf1 = f1v
            best_th = float(th)

    te_f1, te_p, te_r = f1_prec_rec(y_te, (p_te >= best_th).astype(int))
    summary = {
        "model": "PureNumPy_MLP_64_32",
        "train_sec": round(time.time() - t0, 2),
        "train_roc_auc": round(roc_auc_np(y_tr, p_tr), 4),
        "val_roc_auc": round(roc_auc_np(y_val, p_va), 4),
        "test_roc_auc": round(roc_auc_np(y_te, p_te), 4),
        "test_pr_auc": round(pr_auc_np(y_te, p_te), 4),
        "threshold_val": round(best_th, 3),
        "test_f1": round(te_f1, 4),
        "test_precision": round(te_p, 4),
        "test_recall": round(te_r, 4),
    }
    print("\nHeld-Out Spatial Test Metrics:", json.dumps(summary, indent=2))

    out_npz = os.path.join(AI_ROOT, "models", "bund_detector_numpy.npz")
    np.savez(
        out_npz,
        scaler_mean=mean,
        scaler_scale=scale,
        W1=best_weights[0], b1=best_weights[1],
        W2=best_weights[2], b2=best_weights[3],
        W3=best_weights[4], b3=best_weights[5],
        threshold=np.array([best_th], dtype=np.float32),
    )
    print(f"Saved pure NumPy bund model weights: {out_npz}")


if __name__ == "__main__":
    main()
