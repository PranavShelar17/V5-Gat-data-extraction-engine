"""Multi-Date Boundary Evidence Extraction & Canopy Shadow Masking (ACIS V6 Phase 5.3).

Strict Epistemic & Data Protection Guarantees:
  - Separates VERIFIED_INDEPENDENT_DATES (distinct non-NULL acquisition_date values),
    CROSS_PROVIDER_UNKNOWN_DATES (Google vs ESRI z18 with unknown acquisition dates), and
    SINGLE_PROVIDER_NO_DATE cleanly; never fabricates capture dates or treats providers
    without verified dates as proven distinct historical acquisitions.
  - Preserves original imagery arrays untouched and flags canopy/shadow ambiguities for human
    review rather than silently deleting uncertain boundary evidence.
  - Zero cadastral geometry warping, snapping, buffering, clipping, or RAW_BHUNAKSHA mutation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
import hashlib
import math
from pathlib import Path
import time
from typing import Sequence

import cv2
from geoalchemy2.elements import WKTElement
import numpy as np
from PIL import Image
from pyproj import Transformer
import shapely
from shapely.geometry import LineString
from shapely.ops import unary_union
from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from app.alignment.gcp_ingestion import _dec, _deg2tile, _tile2deg
from app.gis.raw_geometry import RawVillageDataset
from app.models.evidence_gcp import BoundaryEvidence
from app.models.governance import AuditLog, ProcessingJob

BOUNDARY_EVIDENCE_VERSION = "v6_phase5_multidate_evidence_1.0"


@dataclass(frozen=True)
class ShadowMaskConfig:
    """Configurable spectral & structural parameters for canopy, shadow & disagreement detection."""

    exg_canopy_threshold: float = 0.14
    exg_veg_threshold: float = 0.06
    shadow_val_threshold: float = 0.26
    shadow_sat_max: float = 0.72
    canopy_shadow_halo_px: int = 25
    shadow_min_weight: float = 0.25
    shadow_attenuation_strength: float = 0.65
    ambiguity_edge_min: float = 0.42
    disagreement_delta_threshold: float = 0.46
    edge_ridge_threshold: float = 0.54
    min_line_length_m: float = 40.0
    simplify_tolerance_m: float = 2.0


@dataclass(frozen=True)
class LandCoverClassification:
    """Per-pixel non-destructive canopy, shadow, vegetation, road, water & ambiguity classification."""

    canopy_mask: np.ndarray
    shadow_mask: np.ndarray
    canopy_cast_shadow_mask: np.ndarray
    vegetation_mask: np.ndarray
    road_cue_mask: np.ndarray
    water_cue_mask: np.ndarray
    ambiguous_mask: np.ndarray
    shadow_weight: np.ndarray
    mask_confidence: float
    canopy_pct: float
    shadow_pct: float
    canopy_cast_shadow_pct: float
    vegetation_pct: float
    road_cue_pct: float
    water_cue_pct: float
    ambiguous_pct: float


@dataclass(frozen=True)
class ImageryObservation:
    """Immutable raster tile mosaic observation tied to verified registry metadata."""

    provider: str
    acquisition_date: date | None
    imagery_id: int | None
    zoom: int
    x_min: int
    y_min: int
    x_max: int
    y_max: int
    tl_lon: float
    tl_lat: float
    br_lon: float
    br_lat: float
    rgb_uint8: np.ndarray
    valid_mask: np.ndarray
    registration_shift_px: tuple[float, float] | None = None
    resolution_m: float | None = None


@dataclass(frozen=True)
class MultiDateEvidenceResult:
    """Outputs & provenance produced from single-date, cross-provider, or verified multi-date imagery."""

    temporal_status: str
    dates_verified: bool
    providers_used: tuple[str, ...]
    imagery_ids_used: tuple[int | None, ...]
    acquisition_dates: tuple[str | None, ...]
    persistent_edge: np.ndarray
    raw_edge_primary: np.ndarray
    disagreement_map: np.ndarray
    primary_landcover: LandCoverClassification
    disagreement_pct: float
    mean_persistence_score: float
    epistemic_note: str


@dataclass(frozen=True)
class VectorEvidenceStats:
    """Summary of extracted boundary evidence lines & persistence results."""

    village_id: int
    village_code: str
    village_name_en: str
    temporal_status: str
    esri_available: bool
    esri_overlap_pct: float
    segments_inserted_by_class: dict[str, int]
    duplicate_skipped_count: int
    total_length_m_by_class: dict[str, float]
    canopy_shadow_pct: float
    ambiguous_pct: float
    disagreement_pct: float
    runtime_sec: float
    job_id: str
    algorithm_version: str


def zhang_suen_thinning(binary_u8: np.ndarray, *, max_iters: int = 20) -> np.ndarray:
    """Fast vectorized Zhang-Suen morphological thinning returning a 1-px wide binary (0/1) skeleton."""
    img = (binary_u8 > 0).astype(np.uint8)
    if img.shape[0] < 3 or img.shape[1] < 3 or not np.any(img):
        return img
    for _ in range(max_iters):
        changed = False
        for step in (0, 1):
            p2 = img[:-2, 1:-1]
            p3 = img[:-2, 2:]
            p4 = img[1:-1, 2:]
            p5 = img[2:, 2:]
            p6 = img[2:, 1:-1]
            p7 = img[2:, :-2]
            p8 = img[1:-1, :-2]
            p9 = img[:-2, :-2]
            center = img[1:-1, 1:-1]

            nb_sum = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            transitions = (
                ((p2 == 0) & (p3 == 1)).astype(np.uint8)
                + ((p3 == 0) & (p4 == 1)).astype(np.uint8)
                + ((p4 == 0) & (p5 == 1)).astype(np.uint8)
                + ((p5 == 0) & (p6 == 1)).astype(np.uint8)
                + ((p6 == 0) & (p7 == 1)).astype(np.uint8)
                + ((p7 == 0) & (p8 == 1)).astype(np.uint8)
                + ((p8 == 0) & (p9 == 1)).astype(np.uint8)
                + ((p9 == 0) & (p2 == 1)).astype(np.uint8)
            )
            if step == 0:
                cond3 = (p2 * p4 * p6) == 0
                cond4 = (p4 * p6 * p8) == 0
            else:
                cond3 = (p2 * p4 * p8) == 0
                cond4 = (p2 * p6 * p8) == 0

            mask = (center == 1) & (nb_sum >= 2) & (nb_sum <= 6) & (transitions == 1) & cond3 & cond4
            if np.any(mask):
                img[1:-1, 1:-1][mask] = 0
                changed = True
        if not changed:
            break
    return img


def _grad_mag(img_f32: np.ndarray, sigma: float = 1.2) -> np.ndarray:
    k = max(3, int(round(sigma * 6.0)) | 1)
    sm = cv2.GaussianBlur(img_f32, (k, k), sigmaX=sigma)
    gx = cv2.Sobel(sm, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(sm, cv2.CV_32F, 0, 1, ksize=3)
    return cv2.magnitude(gx, gy)


def _structure_coherence(gray_f32: np.ndarray, sigma_d: float = 1.2, sigma_i: float = 4.0) -> np.ndarray:
    kd = max(3, int(round(sigma_d * 6.0)) | 1)
    ki = max(3, int(round(sigma_i * 6.0)) | 1)
    sm = cv2.GaussianBlur(gray_f32, (kd, kd), sigmaX=sigma_d)
    gx = cv2.Sobel(sm, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(sm, cv2.CV_32F, 0, 1, ksize=3)
    jxx = cv2.GaussianBlur(gx * gx, (ki, ki), sigmaX=sigma_i)
    jxy = cv2.GaussianBlur(gx * gy, (ki, ki), sigmaX=sigma_i)
    jyy = cv2.GaussianBlur(gy * gy, (ki, ki), sigmaX=sigma_i)
    trace = jxx + jyy
    diff = jxx - jyy
    disc = np.sqrt(np.maximum(0.0, diff * diff + 4.0 * jxy * jxy))
    l1 = 0.5 * (trace + disc)
    l2 = 0.5 * (trace - disc)
    coh = (l1 - l2) / (l1 + l2 + 1e-6)
    return np.clip(coh, 0.0, 1.0).astype(np.float32)


def detect_canopy_shadow_and_landcover(
    rgb_uint8: np.ndarray,
    *,
    config: ShadowMaskConfig = ShadowMaskConfig(),
    raw_edge_map: np.ndarray | None = None,
    valid_mask: np.ndarray | None = None,
) -> LandCoverClassification:
    """Classify canopy, cast shadow, vegetation, road/water cues & ambiguous boundary zones safely."""
    h, w = rgb_uint8.shape[:2]
    vm = valid_mask.astype(bool) if valid_mask is not None else np.ones((h, w), dtype=bool)
    rgb = rgb_uint8.astype(np.float32) / 255.0
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

    hsv = cv2.cvtColor(rgb_uint8, cv2.COLOR_RGB2HSV).astype(np.float32) / 255.0
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]

    exg = 2.0 * g - r - b
    veg_mask = (exg > config.exg_veg_threshold) & vm
    canopy_raw = (exg > config.exg_canopy_threshold) & vm
    canopy_density = cv2.GaussianBlur(canopy_raw.astype(np.float32), (15, 15), sigmaX=4.0)
    canopy_mask = (canopy_density > 0.22) & vm

    halo_k = max(3, int(config.canopy_shadow_halo_px) | 1)
    canopy_prox = cv2.dilate(canopy_mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (halo_k, halo_k))) > 0

    dark_mask = (val < config.shadow_val_threshold) & (sat <= config.shadow_sat_max) & vm
    canopy_cast_shadow_mask = dark_mask & canopy_prox & (~canopy_raw)

    # Dark, spectrally flat/cool water cue away from tree canopy overhang
    local_var = cv2.GaussianBlur((val - cv2.GaussianBlur(val, (7, 7), 1.5)) ** 2, (9, 9), 2.0)
    water_cue_mask = (val < 0.24) & (exg < 0.04) & (local_var < 0.0025) & (~canopy_prox) & vm

    # Neutral low-saturation medium-to-bright linear surface cue (paved/gravel road vs crop field)
    road_cue_mask = (sat < 0.16) & (val >= 0.26) & (val <= 0.88) & (np.abs(exg) < 0.06) & (~canopy_mask) & vm

    # Continuous shadow attenuation weight preserving residual gradients [0.25 .. 1.0]
    cast_prox_soft = np.clip(cv2.GaussianBlur(canopy_cast_shadow_mask.astype(np.float32), (9, 9), 2.0) * 1.8, 0.0, 1.0)
    shadow_weight = np.clip(
        1.0 - config.shadow_attenuation_strength * (dark_mask.astype(np.float32) * np.maximum(np.clip(canopy_density * 2.5, 0.0, 1.0), cast_prox_soft)),
        config.shadow_min_weight,
        1.0,
    ).astype(np.float32)

    if raw_edge_map is not None:
        ambiguous_mask = (raw_edge_map >= config.ambiguity_edge_min) & (canopy_cast_shadow_mask | (dark_mask & canopy_prox)) & vm
    else:
        ambiguous_mask = canopy_cast_shadow_mask & vm

    tot = max(1, int(vm.sum()))
    # Heuristic RGB interpretability confidence (higher when dynamic range is healthy and cast-shadow saturation is moderate)
    amb_frac = float(ambiguous_mask.sum()) / tot
    mask_conf = round(max(0.35, min(0.85, 0.78 - 0.8 * amb_frac)), 4)

    return LandCoverClassification(
        canopy_mask=canopy_mask,
        shadow_mask=dark_mask,
        canopy_cast_shadow_mask=canopy_cast_shadow_mask,
        vegetation_mask=veg_mask,
        road_cue_mask=road_cue_mask,
        water_cue_mask=water_cue_mask,
        ambiguous_mask=ambiguous_mask,
        shadow_weight=shadow_weight,
        mask_confidence=mask_conf,
        canopy_pct=round(float(canopy_mask.sum()) / tot * 100.0, 3),
        shadow_pct=round(float(dark_mask.sum()) / tot * 100.0, 3),
        canopy_cast_shadow_pct=round(float(canopy_cast_shadow_mask.sum()) / tot * 100.0, 3),
        vegetation_pct=round(float(veg_mask.sum()) / tot * 100.0, 3),
        road_cue_pct=round(float(road_cue_mask.sum()) / tot * 100.0, 3),
        water_cue_pct=round(float(water_cue_mask.sum()) / tot * 100.0, 3),
        ambiguous_pct=round(amb_frac * 100.0, 3),
    )


def _compute_edges_and_lc_block(
    rgb_uint8: np.ndarray,
    config: ShadowMaskConfig,
    valid_mask: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, LandCoverClassification]:
    """Process a single contiguous block (either whole small image or a 1024-px strip)."""
    h, w = rgb_uint8.shape[:2]
    vm_bool = valid_mask.astype(bool) if valid_mask is not None else np.ones((h, w), dtype=bool)
    vm = vm_bool.astype(np.float32)

    gray = cv2.cvtColor(rgb_uint8, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
    lab = cv2.cvtColor(rgb_uint8, cv2.COLOR_RGB2LAB).astype(np.float32) / 255.0

    g_fine = _grad_mag(gray, sigma=1.1)
    g_wide = _grad_mag(gray, sigma=2.2)
    g_lab = np.hypot(_grad_mag(lab[:, :, 1], sigma=1.8), _grad_mag(lab[:, :, 2], sigma=1.8))
    coh_wide = _structure_coherence(gray * 255.0, sigma_d=1.2, sigma_i=3.0)

    crop_ratio = np.clip((g_fine - 1.35 * g_wide) / (g_fine + 0.05), 0.0, 0.75)
    raw_comb = np.hypot(0.6 * g_fine + 0.4 * g_wide, 0.85 * g_lab) * (0.40 + 0.60 * coh_wide)
    raw_edge = np.clip(raw_comb / 0.22, 0.0, 1.0) * vm
    crop_suppressed = np.clip(raw_edge * (1.0 - 0.65 * crop_ratio), 0.0, 1.0) * vm

    lc = detect_canopy_shadow_and_landcover(
        rgb_uint8, config=config, raw_edge_map=raw_edge, valid_mask=vm_bool
    )
    masked_edge = np.clip(crop_suppressed * lc.shadow_weight, 0.0, 1.0).astype(np.float32)
    return raw_edge.astype(np.float32), crop_suppressed.astype(np.float32), masked_edge, lc


def compute_multiscale_structural_edges(
    rgb_uint8: np.ndarray,
    *,
    config: ShadowMaskConfig = ShadowMaskConfig(),
    valid_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, LandCoverClassification]:
    """Compute fine+coarse structural edges & canopy/shadow masks safely using low-RAM strips on large mosaics."""
    h, w = rgb_uint8.shape[:2]
    if h * w <= 4_000_000:
        return _compute_edges_and_lc_block(rgb_uint8, config, valid_mask)

    vm_full = valid_mask.astype(bool) if valid_mask is not None else np.ones((h, w), dtype=bool)
    raw_edge = np.zeros((h, w), dtype=np.float32)
    crop_sup = np.zeros((h, w), dtype=np.float32)
    masked_edge = np.zeros((h, w), dtype=np.float32)

    canopy_m = np.zeros((h, w), dtype=bool)
    shadow_m = np.zeros((h, w), dtype=bool)
    cast_m = np.zeros((h, w), dtype=bool)
    veg_m = np.zeros((h, w), dtype=bool)
    road_m = np.zeros((h, w), dtype=bool)
    water_m = np.zeros((h, w), dtype=bool)
    ambig_m = np.zeros((h, w), dtype=bool)
    shad_w = np.ones((h, w), dtype=np.float32)

    stripe_h, halo = 1024, 24
    for y0 in range(0, h, stripe_h):
        y1 = min(h, y0 + stripe_h)
        _, xs_act = np.where(vm_full[y0:y1])
        if len(xs_act) == 0:
            continue
        sx0 = max(0, int(xs_act.min()) - halo)
        sx1 = min(w, int(xs_act.max()) + 1 + halo)
        pt = min(y0, halo)
        pb = min(h - y1, halo)
        sub_rgb = rgb_uint8[y0 - pt : y1 + pb, sx0:sx1]
        sub_vm = vm_full[y0 - pt : y1 + pb, sx0:sx1]
        r_blk, s_blk, m_blk, lc_blk = _compute_edges_and_lc_block(sub_rgb, config, sub_vm)

        ys_sl = slice(pt, sub_rgb.shape[0] - pb)
        raw_edge[y0:y1, sx0:sx1] = r_blk[ys_sl]
        crop_sup[y0:y1, sx0:sx1] = s_blk[ys_sl]
        masked_edge[y0:y1, sx0:sx1] = m_blk[ys_sl]
        canopy_m[y0:y1, sx0:sx1] = lc_blk.canopy_mask[ys_sl]
        shadow_m[y0:y1, sx0:sx1] = lc_blk.shadow_mask[ys_sl]
        cast_m[y0:y1, sx0:sx1] = lc_blk.canopy_cast_shadow_mask[ys_sl]
        veg_m[y0:y1, sx0:sx1] = lc_blk.vegetation_mask[ys_sl]
        road_m[y0:y1, sx0:sx1] = lc_blk.road_cue_mask[ys_sl]
        water_m[y0:y1, sx0:sx1] = lc_blk.water_cue_mask[ys_sl]
        ambig_m[y0:y1, sx0:sx1] = lc_blk.ambiguous_mask[ys_sl]
        shad_w[y0:y1, sx0:sx1] = lc_blk.shadow_weight[ys_sl]

    tot = max(1, int(vm_full.sum()))
    amb_frac = float(ambig_m.sum()) / tot
    lc = LandCoverClassification(
        canopy_mask=canopy_m,
        shadow_mask=shadow_m,
        canopy_cast_shadow_mask=cast_m,
        vegetation_mask=veg_m,
        road_cue_mask=road_m,
        water_cue_mask=water_m,
        ambiguous_mask=ambig_m,
        shadow_weight=shad_w,
        mask_confidence=round(max(0.35, min(0.85, 0.78 - 0.8 * amb_frac)), 4),
        canopy_pct=round(float(canopy_m.sum()) / tot * 100.0, 3),
        shadow_pct=round(float(shadow_m.sum()) / tot * 100.0, 3),
        canopy_cast_shadow_pct=round(float(cast_m.sum()) / tot * 100.0, 3),
        vegetation_pct=round(float(veg_m.sum()) / tot * 100.0, 3),
        road_cue_pct=round(float(road_m.sum()) / tot * 100.0, 3),
        water_cue_pct=round(float(water_m.sum()) / tot * 100.0, 3),
        ambiguous_pct=round(amb_frac * 100.0, 3),
    )
    return raw_edge, crop_sup, masked_edge, lc


def _align_observation_to_primary_in_memory(
    obs: ImageryObservation,
    primary: ImageryObservation,
) -> tuple[np.ndarray, np.ndarray]:
    """Resample secondary imagery into primary grid in memory (never writes or alters cached tiles)."""
    h, w = primary.rgb_uint8.shape[:2]
    same_grid = (
        obs.rgb_uint8.shape[:2] == (h, w)
        and abs(obs.tl_lon - primary.tl_lon) < 1e-8
        and abs(obs.tl_lat - primary.tl_lat) < 1e-8
        and abs(obs.br_lon - primary.br_lon) < 1e-8
        and abs(obs.br_lat - primary.br_lat) < 1e-8
    )
    dx_px, dy_px = obs.registration_shift_px or (0.0, 0.0)
    if same_grid and abs(dx_px) < 1e-3 and abs(dy_px) < 1e-3:
        return obs.rgb_uint8, obs.valid_mask.astype(bool)

    sx0 = (primary.tl_lon - obs.tl_lon) / max(1e-12, obs.br_lon - obs.tl_lon) * obs.rgb_uint8.shape[1]
    sx1 = (primary.br_lon - obs.tl_lon) / max(1e-12, obs.br_lon - obs.tl_lon) * obs.rgb_uint8.shape[1]

    def _merc_y(lat_d: float) -> float:
        return math.log(math.tan(math.pi / 4.0 + math.radians(lat_d) / 2.0))

    om0, om1 = _merc_y(obs.tl_lat), _merc_y(obs.br_lat)
    pm0, pm1 = _merc_y(primary.tl_lat), _merc_y(primary.br_lat)
    sy0 = (om0 - pm0) / max(1e-12, om0 - om1) * obs.rgb_uint8.shape[0]
    sy1 = (om0 - pm1) / max(1e-12, om0 - om1) * obs.rgb_uint8.shape[0]

    # Compensate measured offset from ref->target (Phase 5.2 convention: target + (dx, dy) aligns ref)
    mat = np.array(
        [
            [(sx1 - sx0) / w, 0.0, sx0 - dx_px],
            [0.0, (sy1 - sy0) / h, sy0 - dy_px],
        ],
        dtype=np.float32,
    )
    warped_rgb = cv2.warpAffine(obs.rgb_uint8, mat, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    warped_mask = cv2.warpAffine(
        obs.valid_mask.astype(np.uint8) * 255, mat, (w, h), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP
    ) > 127
    return warped_rgb, warped_mask


def evaluate_multidate_evidence(
    observations: Sequence[ImageryObservation],
    *,
    config: ShadowMaskConfig = ShadowMaskConfig(),
) -> MultiDateEvidenceResult:
    """Fuse observations while enforcing strict distinction between dated multi-pass and unknown dates."""
    if not observations:
        raise ValueError("At least one ImageryObservation is required.")

    primary = observations[0]
    raw_p, sup_p, masked_p, lc_p = compute_multiscale_structural_edges(
        primary.rgb_uint8, config=config, valid_mask=primary.valid_mask
    )

    if len(observations) == 1:
        tot = max(1, int(primary.valid_mask.sum()))
        return MultiDateEvidenceResult(
            temporal_status="SINGLE_PROVIDER_NO_DATE" if primary.acquisition_date is None else "SINGLE_DATED_OBSERVATION",
            dates_verified=primary.acquisition_date is not None,
            providers_used=(primary.provider,),
            imagery_ids_used=(primary.imagery_id,),
            acquisition_dates=(primary.acquisition_date.isoformat() if primary.acquisition_date else None,),
            persistent_edge=masked_p,
            raw_edge_primary=raw_p,
            disagreement_map=np.zeros_like(masked_p),
            primary_landcover=lc_p,
            disagreement_pct=0.0,
            mean_persistence_score=round(float(masked_p.sum()) / tot, 4),
            epistemic_note="SINGLE_OBSERVATION_NO_TEMPORAL_PERSISTENCE_PROOF",
        )

    # Check genuine distinct non-None acquisition dates across observations
    known_dates = {obs.acquisition_date for obs in observations if obs.acquisition_date is not None}
    distinct_providers = {obs.provider for obs in observations}
    all_have_dates = all(obs.acquisition_date is not None for obs in observations)
    dates_verified = all_have_dates and len(known_dates) >= 2

    if dates_verified:
        temporal_status = "VERIFIED_INDEPENDENT_DATES"
        epistemic_note = "PERSISTENCE_DERIVED_FROM_VERIFIED_DISTINCT_ACQUISITION_DATES_NOT_RTK_TRUTH"
    elif len(distinct_providers) >= 2:
        temporal_status = "CROSS_PROVIDER_UNKNOWN_DATES_UNVERIFIED_INDEPENDENCE"
        epistemic_note = (
            "DATES_UNKNOWN_IN_XYZ_CACHE_CONCORDANCE_MEASURED_ACROSS_PROVIDERS_CANNOT_PROVE_INDEPENDENT_EPOCHS"
        )
    else:
        temporal_status = "MULTIPLE_UNDATED_SAME_PROVIDER"
        epistemic_note = "SAME_PROVIDER_UNDATED_OBSERVATIONS_NO_INDEPENDENT_EPOCH_VERIFICATION"

    secondary_edges: list[tuple[np.ndarray, np.ndarray]] = []
    for obs in observations[1:]:
        w_rgb, w_mask = _align_observation_to_primary_in_memory(obs, primary)
        _, _, masked_s, _ = compute_multiscale_structural_edges(w_rgb, config=config, valid_mask=w_mask)
        secondary_edges.append((masked_s, w_mask))

    persistent = masked_p.copy()
    disagree = np.zeros_like(masked_p)
    overlap_total = np.zeros_like(primary.valid_mask, dtype=bool)

    for masked_s, w_mask in secondary_edges:
        both_valid = primary.valid_mask & w_mask
        overlap_total |= both_valid
        # On overlapping pixels, reward edges visible in both; outside overlap preserve primary single-provider score
        conc = np.sqrt(np.clip(masked_p * masked_s, 0.0, 1.0)).astype(np.float32)
        # Allow 5x5 (~1.4 m) registration neighborhood tolerance so 1-px parallax does not trigger false conflict noise
        blur_s = cv2.GaussianBlur(masked_s, (5, 5), sigmaX=1.0)
        blur_p = cv2.GaussianBlur(masked_p, (5, 5), sigmaX=1.0)
        diff = np.maximum(
            np.maximum(0.0, masked_p - 1.15 * blur_s),
            np.maximum(0.0, masked_s - 1.15 * blur_p),
        ).astype(np.float32)
        persistent = np.where(both_valid, conc, persistent)
        disagree = np.where(both_valid, np.maximum(disagree, diff), disagree)

    ov_cnt = max(1, int(overlap_total.sum()))
    dis_mask = (disagree >= config.disagreement_delta_threshold) & overlap_total
    dis_pct = round(float(dis_mask.sum()) / ov_cnt * 100.0, 3)

    tot = max(1, int(primary.valid_mask.sum()))
    return MultiDateEvidenceResult(
        temporal_status=temporal_status,
        dates_verified=dates_verified,
        providers_used=tuple(obs.provider for obs in observations),
        imagery_ids_used=tuple(obs.imagery_id for obs in observations),
        acquisition_dates=tuple(obs.acquisition_date.isoformat() if obs.acquisition_date else None for obs in observations),
        persistent_edge=persistent.astype(np.float32),
        raw_edge_primary=raw_p.astype(np.float32),
        disagreement_map=disagree.astype(np.float32),
        primary_landcover=lc_p,
        disagreement_pct=dis_pct,
        mean_persistence_score=round(float(persistent.sum()) / tot, 4),
        epistemic_note=epistemic_note,
    )


def vectorize_ridge_mask_to_utm_lines(
    score_map: np.ndarray,
    binary_mask: np.ndarray,
    obs: ImageryObservation,
    *,
    metric_epsg: int = 32643,
    min_length_m: float = 30.0,
    simplify_tol_m: float = 1.5,
) -> list[tuple[LineString, float]]:
    """Pre-thin with directional NMS in tile blocks, skeletonize via Zhang-Suen, and batch project."""
    if not np.any(binary_mask):
        return []
    ys_a, xs_a = np.where(binary_mask)
    y0, y1 = max(0, int(ys_a.min()) - 1), min(binary_mask.shape[0], int(ys_a.max()) + 2)
    x0, x1 = max(0, int(xs_a.min()) - 1), min(binary_mask.shape[1], int(xs_a.max()) + 2)

    sub_h, sub_w = y1 - y0, x1 - x0
    block_sz = 2048
    cand_pts: list[np.ndarray] = []
    cand_scores: list[float] = []

    min_span_sq = (max(3.0, min_length_m * 0.25)) ** 2
    for by in range(0, sub_h, block_sz):
        by1 = min(sub_h, by + block_sz)
        for bx in range(0, sub_w, block_sz):
            bx1 = min(sub_w, bx + block_sz)
            blk_bin = binary_mask[y0 + by : y0 + by1, x0 + bx : x0 + bx1]
            if not np.any(blk_bin):
                continue
            blk_sc = score_map[y0 + by : y0 + by1, x0 + bx : x0 + bx1]
            if blk_sc.shape[0] >= 3 and blk_sc.shape[1] >= 3:
                horiz_pk = (blk_sc >= np.roll(blk_sc, 1, axis=1)) & (blk_sc >= np.roll(blk_sc, -1, axis=1))
                vert_pk = (blk_sc >= np.roll(blk_sc, 1, axis=0)) & (blk_sc >= np.roll(blk_sc, -1, axis=0))
                blk_pre = (blk_bin & (horiz_pk | vert_pk)).astype(np.uint8)
            else:
                blk_pre = blk_bin.astype(np.uint8)

            skel_blk = zhang_suen_thinning(blk_pre, max_iters=3)
            cnts, _ = cv2.findContours(skel_blk, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            sh_c, sw_c = blk_sc.shape
            for c in cnts:
                if len(c) < 2:
                    continue
                pts_local = c[:, 0, :].astype(np.float64)
                # For open 1-px skeleton traces, findContours walks forward and folds back over itself; keep single-way arc
                if len(pts_local) >= 3 and abs(float(cv2.contourArea(c))) <= len(pts_local) * 1.5:
                    dists_sq = (pts_local[:, 0] - pts_local[0, 0]) ** 2 + (pts_local[:, 1] - pts_local[0, 1]) ** 2
                    k_far = int(np.argmax(dists_sq))
                    if k_far >= 1:
                        pts_local = pts_local[: k_far + 1]
                span_px_sq = (pts_local[:, 0].max() - pts_local[:, 0].min()) ** 2 + (
                    pts_local[:, 1].max() - pts_local[:, 1].min()
                ) ** 2
                if span_px_sq < min_span_sq:
                    continue
                ix = np.clip(np.rint(pts_local[:, 0]).astype(int), 0, sw_c - 1)
                iy = np.clip(np.rint(pts_local[:, 1]).astype(int), 0, sh_c - 1)
                cand_scores.append(float(np.mean(blk_sc[iy, ix])))
                pts_local[:, 0] += float(x0 + bx) + 0.5
                pts_local[:, 1] += float(y0 + by) + 0.5
                cand_pts.append(pts_local)

    if not cand_pts:
        return []

    h, w = score_map.shape[:2]
    all_pts = np.vstack(cand_pts)
    all_lons = obs.tl_lon + (all_pts[:, 0] / w) * (obs.br_lon - obs.tl_lon)

    def _merc_y(lat_d: float) -> float:
        return math.log(math.tan(math.pi / 4.0 + math.radians(lat_d) / 2.0))

    ym0, ym1 = _merc_y(obs.tl_lat), _merc_y(obs.br_lat)
    all_yms = ym0 - (all_pts[:, 1] / h) * (ym0 - ym1)
    all_lats = np.degrees(2.0 * np.arctan(np.exp(all_yms)) - math.pi / 2.0)

    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{metric_epsg}", always_xy=True)
    all_ux, all_uy = to_utm.transform(all_lons, all_lats)
    all_utm = np.column_stack([all_ux, all_uy])

    out: list[tuple[LineString, float]] = []
    offset = 0
    for pts_local, mean_sc in zip(cand_pts, cand_scores):
        n_v = len(pts_local)
        seg_utm = all_utm[offset : offset + n_v]
        offset += n_v
        ls = LineString(seg_utm)
        if simplify_tol_m > 0:
            ls = ls.simplify(simplify_tol_m, preserve_topology=False)
        if ls.is_empty or ls.geom_type != "LineString" or ls.length < min_length_m:
            continue
        out.append((ls, round(max(0.0, min(1.0, mean_sc)), 4)))

    return out


def load_cached_tile_mosaic_observation(
    dataset: RawVillageDataset,
    provider: str,
    tile_index_z: dict[tuple[int, int], tuple[Path, int]],
    *,
    zoom: int = 18,
    buffer_m: float = 240.0,
    imagery_id: int | None = None,
    acquisition_date: date | None = None,
    registration_shift_px: tuple[float, float] | None = None,
) -> ImageryObservation | None:
    """Assemble cached Web Mercator XYZ tiles into an in-memory mosaic with explicit valid_mask."""
    if not dataset.parcels or not tile_index_z:
        return None
    srid = int(dataset.resolved_metric_epsg)
    to_wgs = Transformer.from_crs(f"EPSG:{srid}", "EPSG:4326", always_xy=True)

    xs = [p.geom_utm.bounds[0] for p in dataset.parcels] + [p.geom_utm.bounds[2] for p in dataset.parcels]
    ys = [p.geom_utm.bounds[1] for p in dataset.parcels] + [p.geom_utm.bounds[3] for p in dataset.parcels]
    min_lon, min_lat = to_wgs.transform(min(xs) - buffer_m, min(ys) - buffer_m)
    max_lon, max_lat = to_wgs.transform(max(xs) + buffer_m, max(ys) + buffer_m)

    xa, ya = _deg2tile(max_lat, min_lon, zoom)
    xb, yb = _deg2tile(min_lat, max_lon, zoom)
    x0, x1 = min(xa, xb), max(xa, xb)
    y0, y1 = min(ya, yb), max(ya, yb)

    w_px = (x1 - x0 + 1) * 256
    h_px = (y1 - y0 + 1) * 256
    rgb_buf = np.zeros((h_px, w_px, 3), dtype=np.uint8)
    valid_mask = np.zeros((h_px, w_px), dtype=bool)
    hits = 0

    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            hit = tile_index_z.get((tx, ty))
            if hit is None:
                continue
            try:
                with Image.open(hit[0]) as im:
                    tile_arr = np.asarray(im.convert("RGB"))
            except Exception:
                continue
            if tile_arr.shape[:2] != (256, 256):
                continue
            px0, py0 = (tx - x0) * 256, (ty - y0) * 256
            rgb_buf[py0 : py0 + 256, px0 : px0 + 256] = tile_arr
            valid_mask[py0 : py0 + 256, px0 : px0 + 256] = True
            hits += 1

    if hits == 0:
        return None
    tl_lat, tl_lon = _tile2deg(x0, y0, zoom)
    br_lat, br_lon = _tile2deg(x1 + 1, y1 + 1, zoom)
    return ImageryObservation(
        provider=provider,
        acquisition_date=acquisition_date,
        imagery_id=imagery_id,
        zoom=zoom,
        x_min=x0,
        y_min=y0,
        x_max=x1,
        y_max=y1,
        tl_lon=tl_lon,
        tl_lat=tl_lat,
        br_lon=br_lon,
        br_lat=br_lat,
        rgb_uint8=rgb_buf,
        valid_mask=valid_mask,
        registration_shift_px=registration_shift_px,
    )


def _persist_evidence_lines_idempotent(
    session: Session,
    *,
    village_id: int,
    metric_epsg: int,
    imagery_id: int | None,
    evidence_class: str,
    lines_with_scores: Sequence[tuple[LineString, float]],
    model_version: str,
    confidence_scale: float = 1.0,
) -> tuple[int, int, float]:
    if not lines_with_scores:
        return 0, 0, 0.0
    existing_hashes = {
        hashlib.sha256(bytes(r)).hexdigest()
        for r in session.execute(
            text(
                "SELECT ST_AsBinary(geom_utm, 'NDR') FROM boundary_evidence "
                "WHERE village_id = :vid AND evidence_class = :ec"
            ),
            {"vid": village_id, "ec": evidence_class},
        ).scalars().all()
    }
    insert_rows: list[dict] = []
    dup = 0
    tot_len = 0.0
    for ls, raw_sc in lines_with_scores:
        h = hashlib.sha256(ls.wkb).hexdigest()
        if h in existing_hashes:
            dup += 1
            continue
        existing_hashes.add(h)
        conf = round(max(0.05, min(0.95, raw_sc * confidence_scale)), 4)
        tot_len += float(ls.length)
        insert_rows.append(
            {
                "village_id": village_id,
                "imagery_id": imagery_id,
                "evidence_class": evidence_class,
                "geom_utm": WKTElement(ls.wkt, srid=metric_epsg),
                "persistence_score": _dec(raw_sc, 4),
                "model_version": model_version,
                "confidence": _dec(conf, 4),
            }
        )
    if insert_rows:
        session.execute(insert(BoundaryEvidence), insert_rows)
    return len(insert_rows), dup, round(tot_len, 3)


def extract_and_persist_village_boundary_evidence(
    session: Session,
    dataset: RawVillageDataset,
    google_tiles_z18: dict[tuple[int, int], tuple[Path, int]],
    esri_tiles_z18: dict[tuple[int, int], tuple[Path, int]],
    *,
    config: ShadowMaskConfig = ShadowMaskConfig(),
) -> tuple[VectorEvidenceStats, LandCoverClassification | None, ImageryObservation | None]:
    """Extract multi-date/cross-provider bunds, canopy shadow ambiguity & disagreement edges into PostGIS."""
    t0 = time.perf_counter()
    vcode = dataset.village_code
    srid = int(dataset.resolved_metric_epsg)

    # Resolve registered `imagery_sources` + Phase 5.2 measured shift provenance cleanly
    img_rows = session.execute(
        text(
            "SELECT imagery_id, provider, acquisition_date, tile_uri FROM imagery_sources "
            "WHERE zoom_level = 18 AND tile_uri LIKE :pat ORDER BY imagery_id ASC"
        ),
        {"pat": f"%{vcode}/z18"},
    ).mappings().all()
    g_info = next((r for r in img_rows if r["provider"] == "GOOGLE_SATELLITE_CACHED"), None)
    e_info = next((r for r in img_rows if r["provider"] == "ESRI_WORLD_IMAGERY_CACHED"), None)

    esri_shift_px: tuple[float, float] | None = None
    if e_info is not None:
        al_row = session.execute(
            text(
                "SELECT metadata_json FROM audit_logs "
                "WHERE action = 'PHASE5_IMAGERY_REGISTRY_AUDIT' AND entity_id = :eid "
                "ORDER BY audit_id DESC LIMIT 1"
            ),
            {"eid": str(e_info["imagery_id"])},
        ).scalar_one_or_none()
        if al_row and isinstance(al_row, dict):
            cp = al_row.get("cross_provider_detail") or {}
            if cp.get("median_dx_px") is not None and cp.get("median_dy_px") is not None:
                esri_shift_px = (float(cp["median_dx_px"]), float(cp["median_dy_px"]))

    g_obs_raw = load_cached_tile_mosaic_observation(
        dataset,
        "GOOGLE_SATELLITE_CACHED",
        google_tiles_z18,
        zoom=18,
        buffer_m=120.0,
        imagery_id=int(g_info["imagery_id"]) if g_info else None,
        acquisition_date=g_info["acquisition_date"] if g_info else None,
    )
    if g_obs_raw is None:
        raise FileNotFoundError(f"Missing Google z18 cache for {dataset.village_name_en} ({vcode})")

    # Build strict 120 m village parcel union ROI BEFORE computing features so corners/neighbors skip immediately
    to_wgs_roi = Transformer.from_crs(f"EPSG:{srid}", "EPSG:4326", always_xy=True)
    roi_utm = unary_union([p.geom_utm for p in dataset.parcels]).buffer(120.0)
    roi_wgs = shapely.transform(roi_utm, lambda c: np.column_stack(to_wgs_roi.transform(c[:, 0], c[:, 1])))
    roi_mask = np.zeros(g_obs_raw.rgb_uint8.shape[:2], dtype=np.uint8)
    h_r, w_r = roi_mask.shape

    def _merc_y_r(lat_d: float) -> float:
        return math.log(math.tan(math.pi / 4.0 + math.radians(lat_d) / 2.0))

    ym0_r, ym1_r = _merc_y_r(g_obs_raw.tl_lat), _merc_y_r(g_obs_raw.br_lat)
    roi_polys = list(roi_wgs.geoms) if hasattr(roi_wgs, "geoms") else [roi_wgs]
    for rp in roi_polys:
        if rp.geom_type != "Polygon" or rp.is_empty:
            continue
        coords = np.asarray(rp.exterior.coords, dtype=np.float64)
        px_x = (coords[:, 0] - g_obs_raw.tl_lon) / max(1e-12, g_obs_raw.br_lon - g_obs_raw.tl_lon) * w_r
        yms = np.array([_merc_y_r(float(lat_v)) for lat_v in coords[:, 1]])
        px_y = (ym0_r - yms) / max(1e-12, ym0_r - ym1_r) * h_r
        cv2.fillPoly(roi_mask, [np.rint(np.column_stack([px_x, px_y])).astype(np.int32)], 1)
    roi_bool = roi_mask > 0
    g_obs = ImageryObservation(
        provider=g_obs_raw.provider,
        acquisition_date=g_obs_raw.acquisition_date,
        imagery_id=g_obs_raw.imagery_id,
        zoom=g_obs_raw.zoom,
        x_min=g_obs_raw.x_min,
        y_min=g_obs_raw.y_min,
        x_max=g_obs_raw.x_max,
        y_max=g_obs_raw.y_max,
        tl_lon=g_obs_raw.tl_lon,
        tl_lat=g_obs_raw.tl_lat,
        br_lon=g_obs_raw.br_lon,
        br_lat=g_obs_raw.br_lat,
        rgb_uint8=g_obs_raw.rgb_uint8,
        valid_mask=g_obs_raw.valid_mask & roi_bool,
        registration_shift_px=g_obs_raw.registration_shift_px,
        resolution_m=g_obs_raw.resolution_m,
    )

    obs_list: list[ImageryObservation] = [g_obs]
    e_obs = None
    esri_overlap_pct = 0.0
    if esri_tiles_z18:
        e_obs = load_cached_tile_mosaic_observation(
            dataset,
            "ESRI_WORLD_IMAGERY_CACHED",
            esri_tiles_z18,
            zoom=18,
            buffer_m=120.0,
            imagery_id=int(e_info["imagery_id"]) if e_info else None,
            acquisition_date=e_info["acquisition_date"] if e_info else None,
            registration_shift_px=esri_shift_px,
        )
        if e_obs is not None:
            obs_list.append(e_obs)
            esri_overlap_pct = round(
                float((e_obs.valid_mask & roi_bool).sum()) / max(1, int(g_obs.valid_mask.sum())) * 100.0, 2
            )

    ev_res = evaluate_multidate_evidence(obs_list, config=config)

    # Partition evidence lines explicitly across epistemic classes (zero silent deletion of ambiguous shadows)
    lc = ev_res.primary_landcover
    g_tot = (ev_res.persistent_edge >= config.edge_ridge_threshold) & roi_bool
    if e_obs is not None:
        ov_mask = g_obs.valid_mask & e_obs.valid_mask & roi_bool
        if ev_res.dates_verified:
            prim_class = "VERIFIED_MULTIDATE_BUND"
            prim_scale = 0.90
        else:
            prim_class = "CROSS_PROVIDER_BUND"
            prim_scale = 0.72  # capped explicitly because dates are unverified
        prim_bin = g_tot & ov_mask & (~lc.ambiguous_mask)
        single_bin = g_tot & (~ov_mask) & (~lc.ambiguous_mask)
        dis_bin = (ev_res.disagreement_map >= config.disagreement_delta_threshold) & ov_mask
    else:
        prim_class = "GOOGLE_SINGLE_EPOCH_BUND"
        prim_scale = 0.60
        prim_bin = g_tot & (~lc.ambiguous_mask)
        single_bin = np.zeros_like(prim_bin)
        dis_bin = np.zeros_like(prim_bin)

    amb_bin = (ev_res.raw_edge_primary >= config.ambiguity_edge_min) & lc.ambiguous_mask & roi_bool

    class_masks: list[tuple[str, np.ndarray, np.ndarray, float]] = [
        (prim_class, ev_res.persistent_edge, prim_bin, prim_scale),
    ]
    if np.any(single_bin):
        class_masks.append(("GOOGLE_SINGLE_EPOCH_BUND", ev_res.persistent_edge, single_bin, 0.60))
    if np.any(amb_bin):
        class_masks.append(("AMBIGUOUS_CANOPY_EDGE", ev_res.raw_edge_primary, amb_bin, 0.40))
    if np.any(dis_bin):
        class_masks.append(("PROVIDER_DISAGREEMENT_EDGE", ev_res.disagreement_map, dis_bin, 0.35))

    ins_by_cls: dict[str, int] = {}
    len_by_cls: dict[str, float] = {}
    tot_dup = 0
    for cls_name, sc_map, b_mask, scale in class_masks:
        lines = vectorize_ridge_mask_to_utm_lines(
            sc_map,
            b_mask,
            g_obs,
            metric_epsg=srid,
            min_length_m=config.min_line_length_m,
            simplify_tol_m=config.simplify_tolerance_m,
        )
        n_ins, n_dup, l_m = _persist_evidence_lines_idempotent(
            session,
            village_id=dataset.village_id,
            metric_epsg=srid,
            imagery_id=g_obs.imagery_id,
            evidence_class=cls_name,
            lines_with_scores=lines,
            model_version=BOUNDARY_EVIDENCE_VERSION,
            confidence_scale=scale,
        )
        ins_by_cls[cls_name] = n_ins
        len_by_cls[cls_name] = l_m
        tot_dup += n_dup

    rt = round(time.perf_counter() - t0, 3)
    job = ProcessingJob(
        scope_type="VILLAGE",
        scope_id=f"EVIDENCE:{vcode}",
        status="SUCCEEDED",
        runtime_sec=_dec(rt, 3),
    )
    session.add(job)
    session.flush()

    session.add(
        AuditLog(
            action="PHASE5_MULTIDATE_EVIDENCE_AUDIT",
            entity_type="villages",
            entity_id=str(dataset.village_id),
            after_hash=hashlib.sha256(f"{vcode}:{sum(ins_by_cls.values())}:{ev_res.temporal_status}".encode()).hexdigest(),
            metadata_json={
                "village_code": vcode,
                "village_name_en": dataset.village_name_en,
                "temporal_status": ev_res.temporal_status,
                "dates_verified": ev_res.dates_verified,
                "providers_used": list(ev_res.providers_used),
                "imagery_ids_used": list(ev_res.imagery_ids_used),
                "acquisition_dates": list(ev_res.acquisition_dates),
                "esri_available": e_obs is not None,
                "esri_overlap_pct": esri_overlap_pct,
                "esri_shift_applied_px": list(esri_shift_px) if esri_shift_px else None,
                "canopy_pct": lc.canopy_pct,
                "shadow_pct": lc.shadow_pct,
                "canopy_cast_shadow_pct": lc.canopy_cast_shadow_pct,
                "vegetation_pct": lc.vegetation_pct,
                "road_cue_pct": lc.road_cue_pct,
                "water_cue_pct": lc.water_cue_pct,
                "ambiguous_pct": lc.ambiguous_pct,
                "mask_confidence": lc.mask_confidence,
                "disagreement_pct": ev_res.disagreement_pct,
                "segments_inserted_by_class": ins_by_cls,
                "total_length_m_by_class": len_by_cls,
                "duplicate_skipped_count": tot_dup,
                "epistemic_note": ev_res.epistemic_note,
                "job_id": str(job.job_id),
                "algorithm_version": BOUNDARY_EVIDENCE_VERSION,
            },
        )
    )
    session.flush()

    stats = VectorEvidenceStats(
        village_id=dataset.village_id,
        village_code=vcode,
        village_name_en=dataset.village_name_en,
        temporal_status=ev_res.temporal_status,
        esri_available=e_obs is not None,
        esri_overlap_pct=esri_overlap_pct,
        segments_inserted_by_class=ins_by_cls,
        duplicate_skipped_count=tot_dup,
        total_length_m_by_class=len_by_cls,
        canopy_shadow_pct=lc.canopy_cast_shadow_pct,
        ambiguous_pct=lc.ambiguous_pct,
        disagreement_pct=ev_res.disagreement_pct,
        runtime_sec=rt,
        job_id=str(job.job_id),
        algorithm_version=BOUNDARY_EVIDENCE_VERSION,
    )
    return stats, lc, g_obs
