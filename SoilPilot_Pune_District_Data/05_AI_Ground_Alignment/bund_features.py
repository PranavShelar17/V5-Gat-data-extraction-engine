"""Vectorized OpenCV/NumPy multi-scale feature extractor for ground bund detection."""

import cv2
import numpy as np


FEATURE_NAMES = [
    "gray_norm",
    "l_chan",
    "a_chan",
    "b_chan",
    "sat_hsv",
    "val_hsv",
    "exg",
    "ndgr",
    "grad_g1",
    "grad_g2",
    "grad_g4",
    "grad_exg_2",
    "grad_lab_2",
    "coherence_s",
    "coherence_m",
    "coherence_l",
    "ridge_tophat_5",
    "ditch_blackhat_5",
    "ridge_tophat_11",
    "ditch_blackhat_11",
    "local_contrast_5",
    "local_contrast_11",
    "exg_contrast_9",
    "laplacian_abs_2",
]


def _grad_mag(channel: np.ndarray, sigma: float) -> np.ndarray:
    k = int(max(3, 2 * round(2 * sigma) + 1))
    sm = cv2.GaussianBlur(channel, (k, k), sigmaX=sigma) if sigma > 0.3 else channel
    gx = cv2.Sobel(sm, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(sm, cv2.CV_32F, 0, 1, ksize=3)
    return np.hypot(gx, gy)


def _structure_coherence(gray: np.ndarray, grad_sigma: float, win_sigma: float) -> np.ndarray:
    """Computes structure tensor coherence in [0, 1] highlighting continuous linear features."""
    k_g = int(max(3, 2 * round(2 * grad_sigma) + 1))
    sm = cv2.GaussianBlur(gray, (k_g, k_g), sigmaX=grad_sigma)
    gx = cv2.Sobel(sm, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(sm, cv2.CV_32F, 0, 1, ksize=3)

    k_w = int(max(5, 2 * round(2.5 * win_sigma) + 1))
    jxx = cv2.GaussianBlur(gx * gx, (k_w, k_w), sigmaX=win_sigma)
    jxy = cv2.GaussianBlur(gx * gy, (k_w, k_w), sigmaX=win_sigma)
    jyy = cv2.GaussianBlur(gy * gy, (k_w, k_w), sigmaX=win_sigma)

    num = (jxx - jyy) ** 2 + 4.0 * (jxy ** 2)
    den = (jxx + jyy + 1e-6) ** 2
    coh = np.sqrt(np.clip(num / den, 0.0, 1.0))
    # Weight slightly by energy so perfectly flat patches don't produce noisy high coherence
    energy = 1.0 - np.exp(-(jxx + jyy) / 25.0)
    return (coh * energy).astype(np.float32)


def extract_pixel_features(rgb_uint8: np.ndarray) -> np.ndarray:
    """Computes (H, W, F) float32 feature tensor cleanly from a Zoom-18 RGB mosaic."""
    rgb = rgb_uint8.astype(np.float32) / 255.0
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

    gray = cv2.cvtColor(rgb_uint8, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    lab = cv2.cvtColor(rgb_uint8, cv2.COLOR_RGB2LAB).astype(np.float32) / 255.0
    hsv = cv2.cvtColor(rgb_uint8, cv2.COLOR_RGB2HSV).astype(np.float32) / 255.0

    # Vegetation & bare-soil contrast indices
    exg = (2.0 * g - r - b).astype(np.float32)
    ndgr = ((g - r) / (g + r + 1e-4)).astype(np.float32)

    grad_g1 = _grad_mag(gray, 1.0)
    grad_g2 = _grad_mag(gray, 2.0)
    grad_g4 = _grad_mag(gray, 4.0)
    grad_exg_2 = _grad_mag(exg, 1.8)
    grad_lab_2 = np.hypot(_grad_mag(lab[:, :, 1], 1.8), _grad_mag(lab[:, :, 2], 1.8))

    coh_s = _structure_coherence(gray * 255.0, 1.0, 2.5)
    coh_m = _structure_coherence(gray * 255.0, 1.5, 5.0)
    coh_l = _structure_coherence(gray * 255.0, 2.0, 9.0)

    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    k11 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    gray_255 = (gray * 255.0).astype(np.float32)
    top5 = cv2.morphologyEx(gray_255, cv2.MORPH_TOPHAT, k5) / 255.0
    blk5 = cv2.morphologyEx(gray_255, cv2.MORPH_BLACKHAT, k5) / 255.0
    top11 = cv2.morphologyEx(gray_255, cv2.MORPH_TOPHAT, k11) / 255.0
    blk11 = cv2.morphologyEx(gray_255, cv2.MORPH_BLACKHAT, k11) / 255.0

    dil5 = cv2.dilate(gray, k5)
    ero5 = cv2.erode(gray, k5)
    loc_c5 = dil5 - ero5

    dil11 = cv2.dilate(gray, k11)
    ero11 = cv2.erode(gray, k11)
    loc_c11 = dil11 - ero11

    k9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    exg_c9 = cv2.dilate(exg, k9) - cv2.erode(exg, k9)

    sm2 = cv2.GaussianBlur(gray, (5, 5), 1.5)
    lap2 = np.abs(cv2.Laplacian(sm2, cv2.CV_32F, ksize=3))

    feats = np.stack(
        [
            gray,
            lab[:, :, 0],
            lab[:, :, 1],
            lab[:, :, 2],
            hsv[:, :, 1],
            hsv[:, :, 2],
            exg,
            ndgr,
            grad_g1,
            grad_g2,
            grad_g4,
            grad_exg_2,
            grad_lab_2,
            coh_s,
            coh_m,
            coh_l,
            top5,
            blk5,
            top11,
            blk11,
            loc_c5,
            loc_c11,
            exg_c9,
            lap2,
        ],
        axis=-1,
    ).astype(np.float32)
    return feats


def predict_bund_attraction_numpy(
    rgb_uint8: np.ndarray,
    weights_npz_path: str,
    roi_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Predicts ground bund probabilities in memory-safe tiled horizontal stripes
    with 32px overlap halo so even giant villages (>100 MP) stay under ~1.2 GB RAM.
    When roi_mask (bool HxW) is provided, skips blank regions outside the buffered village
    and folds feature standardization directly into layer-1 weights for 2x speedup.
    """
    wb = np.load(weights_npz_path)
    mean = wb["scaler_mean"].astype(np.float32)
    scale = wb["scaler_scale"].astype(np.float32)
    W1, b1 = wb["W1"].astype(np.float32), wb["b1"].astype(np.float32)
    W2, b2 = wb["W2"].astype(np.float32), wb["b2"].astype(np.float32)
    W3, b3 = wb["W3"].astype(np.float32), wb["b3"].astype(np.float32)

    # Algebraically fold standardization (x - mean) / scale into W1, b1 once
    W1_eff = (W1 / scale[:, None]).astype(np.float32)
    b1_eff = (b1 - (mean / scale) @ W1).astype(np.float32)

    h, w, _ = rgb_uint8.shape
    p_blend = np.zeros((h, w), dtype=np.float32)
    struct_raw = np.zeros((h, w), dtype=np.float32)
    grad_samples = []

    stripe_h = 1024
    halo = 32
    chunk = 400_000

    for y0 in range(0, h, stripe_h):
        y1 = min(h, y0 + stripe_h)
        if roi_mask is not None:
            ys_roi, xs_roi = np.where(roi_mask[y0:y1])
            if len(xs_roi) == 0:
                continue
            x0_col = max(0, int(xs_roi.min()) - halo)
            x1_col = min(w, int(xs_roi.max()) + 1 + halo)
        else:
            x0_col, x1_col = 0, w

        pad_top = min(y0, halo)
        pad_bot = min(h - y1, halo)
        pad_left = min(x0_col, halo) if roi_mask is not None else 0
        pad_right = min(w - x1_col, halo) if roi_mask is not None else 0

        # Tight bounding box with halo around active columns in this stripe
        sub_x0 = x0_col - pad_left if roi_mask is None else max(0, int(xs_roi.min()) - halo)
        sub_x1 = x1_col + pad_right if roi_mask is None else min(w, int(xs_roi.max()) + 1 + halo)
        sub_rgb = rgb_uint8[y0 - pad_top : y1 + pad_bot, sub_x0:sub_x1]

        feats = extract_pixel_features(sub_rgb)
        sh, sw, c = feats.shape
        valid_feats = feats[pad_top : sh - pad_bot]
        vh = valid_feats.shape[0]

        g_sub = valid_feats[:, :, 12]
        c_sub = valid_feats[:, :, 14]
        struct_raw[y0:y1, sub_x0:sub_x1] = g_sub * (0.4 + 0.6 * c_sub)

        if roi_mask is not None:
            sub_mask = roi_mask[y0:y1, sub_x0:sub_x1]
            active_idx = np.flatnonzero(sub_mask)
            if len(active_idx) > 0:
                grad_samples.append(g_sub[sub_mask][::16])
                flat = valid_feats.reshape(-1, c)[active_idx]
                probs_act = np.empty(len(flat), dtype=np.float32)
                for s in range(0, len(flat), chunk):
                    e = min(len(flat), s + chunk)
                    h1 = np.maximum(0.0, flat[s:e] @ W1_eff + b1_eff)
                    h2 = np.maximum(0.0, h1 @ W2 + b2)
                    logits = np.clip((h2 @ W3 + b3).ravel(), -25.0, 25.0)
                    probs_act[s:e] = 1.0 / (1.0 + np.exp(-logits))
                out_tile = np.zeros(vh * sw, dtype=np.float32)
                out_tile[active_idx] = probs_act
                p_blend[y0:y1, sub_x0:sub_x1] = out_tile.reshape(vh, sw)
        else:
            grad_samples.append(g_sub[::4, ::4].ravel())
            flat = valid_feats.reshape(-1, c)
            probs = np.empty(len(flat), dtype=np.float32)
            for s in range(0, len(flat), chunk):
                e = min(len(flat), s + chunk)
                h1 = np.maximum(0.0, flat[s:e] @ W1_eff + b1_eff)
                h2 = np.maximum(0.0, h1 @ W2 + b2)
                logits = np.clip((h2 @ W3 + b3).ravel(), -25.0, 25.0)
                probs[s:e] = 1.0 / (1.0 + np.exp(-logits))
            p_blend[y0:y1, sub_x0:sub_x1] = probs.reshape(vh, sw)

    if grad_samples:
        cat_samp = np.concatenate(grad_samples)
        p95 = float(np.percentile(cat_samp, 95)) + 1e-6 if len(cat_samp) > 0 else 1.0
    else:
        p95 = 1.0

    # Blend in-place to avoid allocating a second full-resolution float32 buffer
    p_blend *= 0.72
    struct_raw *= (0.28 / p95)
    np.clip(struct_raw, 0.0, 0.28, out=struct_raw)
    p_blend += struct_raw
    np.clip(p_blend, 0.0, 1.0, out=p_blend)
    return p_blend, p_blend


def predict_v2_fields_numpy(
    rgb_uint8: np.ndarray,
    weights_npz_path: str,
    roi_mask: np.ndarray | None = None,
    return_water: bool = False,
) -> tuple:
    """
    Single-pass memory-safe V2/V3 feature & model inference returning:
      - p_bund: combined neural bund + multi-scale LAB region contrast probability
      - c_wall: clean structural edge strength for road/canal/river curbs
      - c_int:  non-negative Difference-of-Gaussians road/water ribbon interior contrast
      - c_wat:  (when return_water=True) dedicated smooth dark water channel for rivers/lakes/canals
    """
    wb = np.load(weights_npz_path)
    mean = wb["scaler_mean"].astype(np.float32)
    scale = wb["scaler_scale"].astype(np.float32)
    W1, b1 = wb["W1"].astype(np.float32), wb["b1"].astype(np.float32)
    W2, b2 = wb["W2"].astype(np.float32), wb["b2"].astype(np.float32)
    W3, b3 = wb["W3"].astype(np.float32), wb["b3"].astype(np.float32)

    W1_eff = (W1 / scale[:, None]).astype(np.float32)
    b1_eff = (b1 - (mean / scale) @ W1).astype(np.float32)

    h, w, _ = rgb_uint8.shape
    p_bund = np.zeros((h, w), dtype=np.float32)
    struct_raw = np.zeros((h, w), dtype=np.float32)
    c_wall = np.zeros((h, w), dtype=np.float32)
    raw_surf = np.zeros((h, w), dtype=np.float32)
    veg_pen = np.zeros((h, w), dtype=np.float32)
    raw_wat = np.zeros((h, w), dtype=np.float32) if return_water else None
    grad_samples = []

    stripe_h, halo, chunk = 1024, 32, 400_000
    for y0 in range(0, h, stripe_h):
        y1 = min(h, y0 + stripe_h)
        if roi_mask is not None:
            _, xs_roi = np.where(roi_mask[y0:y1])
            if len(xs_roi) == 0:
                continue
            sub_x0 = max(0, int(xs_roi.min()) - halo)
            sub_x1 = min(w, int(xs_roi.max()) + 1 + halo)
        else:
            sub_x0, sub_x1 = 0, w

        pad_top = min(y0, halo)
        pad_bot = min(h - y1, halo)
        sub_rgb = rgb_uint8[y0 - pad_top : y1 + pad_bot, sub_x0:sub_x1]

        feats = extract_pixel_features(sub_rgb)
        sh, sw, c = feats.shape
        valid_feats = feats[pad_top : sh - pad_bot]
        vh = valid_feats.shape[0]

        sat_sub = valid_feats[:, :, 4]
        val_sub = valid_feats[:, :, 5]
        exg_sub = valid_feats[:, :, 6]
        g1_sub = valid_feats[:, :, 8]
        glab_sub = valid_feats[:, :, 12]
        coh_sub = valid_feats[:, :, 14]

        struct_raw[y0:y1, sub_x0:sub_x1] = glab_sub * (0.4 + 0.6 * coh_sub)
        g_comb = np.hypot(g1_sub, 0.85 * glab_sub)
        dir_e = cv2.GaussianBlur(g_comb, (11, 11), 3.0)
        c_wall[y0:y1, sub_x0:sub_x1] = np.clip(g_comb / 0.28, 0.0, 1.0) * (0.5 + 0.5 * np.clip(dir_e / 0.16, 0.0, 1.0))

        asph = np.clip((0.36 - sat_sub) / 0.25, 0.0, 1.0) * np.clip((0.08 - exg_sub) / 0.14, 0.0, 1.0)
        wat = np.clip((0.46 - val_sub) / 0.24, 0.0, 1.0) * np.clip((0.45 - sat_sub) / 0.30, 0.0, 1.0)
        raw_surf[y0:y1, sub_x0:sub_x1] = np.maximum(asph, 0.85 * wat)
        veg_pen[y0:y1, sub_x0:sub_x1] = 0.45 * np.clip(exg_sub / 0.14, 0.0, 1.0)

        if raw_wat is not None:
            rgb_v = sub_rgb[pad_top : sh - pad_bot].astype(np.float32) / 255.0
            b_r = rgb_v[:, :, 2] - rgb_v[:, :, 0]
            g_r = rgb_v[:, :, 1] - rgb_v[:, :, 0]
            b_g = rgb_v[:, :, 2] - rgb_v[:, :, 1]
            rough_v = np.abs(val_sub - cv2.GaussianBlur(val_sub, (0, 0), 2.0))
            raw_wat[y0:y1, sub_x0:sub_x1] = (
                np.clip((0.46 - val_sub) / 0.17, 0.0, 1.0)
                * np.clip((b_r - 0.032) / 0.075, 0.0, 1.0)
                * np.clip((g_r - 0.020) / 0.055, 0.0, 1.0)
                * np.clip((b_g + 0.015) / 0.040, 0.0, 1.0)
                * np.clip((0.07 - exg_sub) / 0.09, 0.0, 1.0)
                * np.clip((0.055 - rough_v) / 0.04, 0.0, 1.0)
            )

        if roi_mask is not None:
            sub_mask = roi_mask[y0:y1, sub_x0:sub_x1]
            active_idx = np.flatnonzero(sub_mask)
            if len(active_idx) > 0:
                grad_samples.append(glab_sub[sub_mask][::16])
                flat = valid_feats.reshape(-1, c)[active_idx]
                probs_act = np.empty(len(flat), dtype=np.float32)
                for s in range(0, len(flat), chunk):
                    e = min(len(flat), s + chunk)
                    h1 = np.maximum(0.0, flat[s:e] @ W1_eff + b1_eff)
                    h2 = np.maximum(0.0, h1 @ W2 + b2)
                    logits = np.clip((h2 @ W3 + b3).ravel(), -25.0, 25.0)
                    probs_act[s:e] = 1.0 / (1.0 + np.exp(-logits))
                out_tile = np.zeros(vh * sw, dtype=np.float32)
                out_tile[active_idx] = probs_act
                p_bund[y0:y1, sub_x0:sub_x1] = out_tile.reshape(vh, sw)
        else:
            grad_samples.append(glab_sub[::4, ::4].ravel())
            flat = valid_feats.reshape(-1, c)
            probs = np.empty(len(flat), dtype=np.float32)
            for s in range(0, len(flat), chunk):
                e = min(len(flat), s + chunk)
                h1 = np.maximum(0.0, flat[s:e] @ W1_eff + b1_eff)
                h2 = np.maximum(0.0, h1 @ W2 + b2)
                logits = np.clip((h2 @ W3 + b3).ravel(), -25.0, 25.0)
                probs[s:e] = 1.0 / (1.0 + np.exp(-logits))
            p_bund[y0:y1, sub_x0:sub_x1] = probs.reshape(vh, sw)

    if grad_samples:
        cat_samp = np.concatenate(grad_samples)
        p95 = float(np.percentile(cat_samp, 95)) + 1e-6 if len(cat_samp) > 0 else 1.0
    else:
        p95 = 1.0

    # Combine neural bund probability + structural coherence + LAB edge wall strength
    p_bund *= 0.72
    struct_raw *= (0.28 / p95)
    np.clip(struct_raw, 0.0, 0.28, out=struct_raw)
    p_bund += struct_raw
    np.clip(p_bund, 0.0, 1.0, out=p_bund)
    p_bund *= 0.58
    p_bund += 0.42 * c_wall
    np.clip(p_bund, 0.0, 1.0, out=p_bund)
    del struct_raw

    # Difference-of-Gaussians Ribbon Contrast strictly >= 0 (no wide-bare-soil or shoulder-blur artifacts!)
    ds_surf = cv2.resize(raw_surf, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    bg_ds = cv2.GaussianBlur(ds_surf, (0, 0), sigmaX=4.5)
    bg_surf = cv2.resize(bg_ds, (w, h), interpolation=cv2.INTER_LINEAR)
    raw_surf -= 0.88 * bg_surf
    raw_surf *= 2.5
    raw_surf -= veg_pen
    np.clip(raw_surf, 0.0, 1.0, out=raw_surf)
    del ds_surf, bg_ds, bg_surf, veg_pen

    if raw_wat is not None:
        ds_w = cv2.resize(raw_wat, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
        sm_w_ds = cv2.GaussianBlur(ds_w, (0, 0), sigmaX=1.25)
        sm_w = cv2.resize(sm_w_ds, (w, h), interpolation=cv2.INTER_LINEAR)
        c_wat = np.clip((sm_w - 0.14) / 0.35, 0.0, 1.0).astype(np.float32)
        del ds_w, sm_w_ds, sm_w, raw_wat
        gx_w = cv2.Sobel(c_wat, cv2.CV_32F, 1, 0, ksize=3)
        gy_w = cv2.Sobel(c_wat, cv2.CV_32F, 0, 1, ksize=3)
        wat_bank = np.clip(np.hypot(gx_w, gy_w) * 1.6, 0.0, 1.0)
        np.maximum(c_wall, 0.92 * wat_bank, out=c_wall)
        del gx_w, gy_w, wat_bank
        return p_bund, c_wall, raw_surf, c_wat

    return p_bund, c_wall, raw_surf


def predict_v3_fields_numpy(
    rgb_uint8: np.ndarray,
    weights_npz_path: str,
    roi_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Single-pass V3 inference returning (p_bund, c_wall, c_int, c_wat)."""
    return predict_v2_fields_numpy(rgb_uint8, weights_npz_path, roi_mask=roi_mask, return_water=True)
