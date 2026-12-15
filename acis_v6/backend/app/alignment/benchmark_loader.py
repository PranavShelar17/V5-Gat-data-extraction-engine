"""Malegaon_Khurd Benchmark Archival & Historical Reference Loader (ACIS V6 Phase 5.1).

Safely archives the external user visual KMZ (`final_gat_mmkh.kmz`) inside `acis_v6/data/reference/`
without altering source files, records complete SHA-256 & CRS provenance, deduplicates/validates
reference polygons read-only in memory, and extracts homologous 3-way+ Gat corner correspondences
tagged strictly as non-RTK visual `BENCHMARK_KMZ` references (`SOFT` tier).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import zipfile

import defusedxml.ElementTree as ET
import numpy as np
from pyproj import Transformer
import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import orient
from shapely.validation import explain_validity, make_valid

from app.core.config import ACIS_V6_ROOT
from app.gis.planar_graph import VillagePlanarGraph
from app.gis.precision import resolve_utm_epsg
from app.gis.raw_geometry import RawVillageDataset
from app.ingestion.base import compute_file_sha256, ensure_non_empty_file

BENCHMARK_LOADER_VERSION = "v6_mmkh_benchmark_loader_1.0"
DEFAULT_SOURCE_MMKH_KMZ = Path(
    r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795669823894_9ab0de4c.kmz"
)
DEFAULT_ARCHIVE_DIR = ACIS_V6_ROOT / "data" / "reference"
ARCHIVE_FILENAME = "malegaon_khurd_benchmark.kmz"
ARCHIVE_MANIFEST_FILENAME = "malegaon_khurd_benchmark_manifest.json"


@dataclass(frozen=True)
class BenchmarkArchiveManifest:
    """Immutable archival provenance record for `final_gat_mmkh.kmz`."""

    original_source_path: str
    archived_kmz_path: Path
    manifest_json_path: Path
    file_size_bytes: int
    sha256: str
    zip_entries: tuple[str, ...]
    source_crs: str
    interpreted_crs: str
    target_metric_epsg: int
    reference_type: str
    verification_status: str
    placemark_count: int
    named_placemark_count: int
    unnamed_placemark_count: int
    raw_polygon_count: int
    unique_gat_name_count: int
    multi_part_gats: dict[str, int]
    invalid_raw_rings: tuple[tuple[str, str], ...]
    bounds_wgs84: tuple[float, float, float, float]
    archived_at_utc: datetime
    reused_existing_archive: bool


@dataclass(frozen=True)
class CleanBenchmarkParcel:
    """In-memory cleaned reference polygon for one benchmark Gat (archive never modified)."""

    gat_no: str
    raw_part_count: int
    was_invalid_raw: bool
    validity_note_raw: str | None
    geom_utm: Polygon
    centroid_shift_vs_raw_m: float | None
    is_extreme_outlier: bool


@dataclass(frozen=True)
class CleanBenchmarkDataset:
    """Parsed Malegaon_Khurd benchmark dataset with duplicate & outlier separation."""

    kmz_path: Path
    kmz_sha256: str
    metric_epsg: int
    clean_by_gat: dict[str, CleanBenchmarkParcel]
    unnamed_polygons_utm: tuple[Polygon, ...]
    duplicate_gats_resolved: tuple[str, ...]
    invalid_raw_gats: tuple[tuple[str, str], ...]
    extreme_outliers: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class BenchmarkCorrespondence:
    """Homologous triple-junction visual correspondence (never treated as RTK survey)."""

    corr_id: str
    gat_nos: tuple[str, ...]
    orig_x: float
    orig_y: float
    target_x: float
    target_y: float
    shift_m: float
    corner_spread_m: float
    stratum_id: str
    source: str
    constraint_tier: str
    horizontal_accuracy_m: float
    confidence: float


def _parse_kml_coords(coord_text: str | None) -> list[tuple[float, float]]:
    if not coord_text:
        return []
    pts: list[tuple[float, float]] = []
    for tok in coord_text.strip().split():
        parts = tok.split(",")
        if len(parts) >= 2:
            pts.append((float(parts[0]), float(parts[1])))
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts


def _extract_dominant_polygon(geom: BaseGeometry) -> Polygon | None:
    if geom is None or geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return geom
    if isinstance(geom, MultiPolygon) or hasattr(geom, "geoms"):
        polys = [g for g in geom.geoms if isinstance(g, Polygon) and not g.is_empty and g.area > 0]
        if polys:
            return max(polys, key=lambda p: p.area)
    return None


def _normalize_gat_name(raw_name: str) -> str:
    txt = re.sub(r"^\s*gat\s*[-_:.#]*\s*", "", raw_name.strip(), flags=re.IGNORECASE)
    return txt.strip()


def _reproject_geom(transformer: Transformer, geom: BaseGeometry) -> BaseGeometry:
    if geom.is_empty:
        return geom
    return shapely.transform(
        geom,
        lambda coords: coords if len(coords) == 0 else np.column_stack(transformer.transform(coords[:, 0], coords[:, 1])),
    )


def _inspect_kmz_raw(kmz_path: Path) -> dict:
    with zipfile.ZipFile(kmz_path, "r") as zf:
        zip_entries = tuple(sorted(zf.namelist()))
        kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
        if not kml_names:
            raise ValueError(f"KMZ archive contains no .kml document: {kmz_path}")
        raw_xml = zf.read(kml_names[0])

    root = ET.fromstring(raw_xml)
    pms = root.findall(".//{*}Placemark")
    named_cnt = 0
    unnamed_cnt = 0
    raw_poly_cnt = 0
    poly_by_name: dict[str, int] = {}
    invalid_rings: list[tuple[str, str]] = []
    all_lons: list[float] = []
    all_lats: list[float] = []

    for pm in pms:
        name_el = pm.find("{*}name")
        raw_name = (name_el.text or "").strip() if name_el is not None else ""
        if raw_name:
            named_cnt += 1
        else:
            unnamed_cnt += 1
        for poly_el in pm.findall(".//{*}Polygon"):
            raw_poly_cnt += 1
            if raw_name:
                poly_by_name[raw_name] = poly_by_name.get(raw_name, 0) + 1
            outer_el = poly_el.find(".//{*}outerBoundaryIs/{*}LinearRing/{*}coordinates")
            if outer_el is None or not outer_el.text:
                outer_el = poly_el.find("{*}coordinates")
            ext_pts = _parse_kml_coords(outer_el.text if outer_el is not None else None)
            if len(ext_pts) < 4:
                continue
            for x, y in ext_pts:
                if not (-180.0 <= x <= 180.0 and -90.0 <= y <= 90.0):
                    raise ValueError(f"KMZ coordinate out of WGS84 bounds for {raw_name!r}: {(x, y)}")
                all_lons.append(x)
                all_lats.append(y)
            holes = []
            for ie in poly_el.findall(".//{*}innerBoundaryIs/{*}LinearRing/{*}coordinates"):
                hp = _parse_kml_coords(ie.text)
                if len(hp) >= 4:
                    holes.append(hp)
            g = Polygon(ext_pts, holes if holes else None)
            if not g.is_valid:
                invalid_rings.append((raw_name or "UNNAMED", explain_validity(g)))

    if not all_lons:
        raise ValueError(f"No valid polygon coordinates found inside KMZ: {kmz_path}")

    center_lon = (min(all_lons) + max(all_lons)) / 2.0
    center_lat = (min(all_lats) + max(all_lats)) / 2.0
    metric_epsg = resolve_utm_epsg(center_lon, center_lat)

    return {
        "zip_entries": zip_entries,
        "placemark_count": len(pms),
        "named_placemark_count": named_cnt,
        "unnamed_placemark_count": unnamed_cnt,
        "raw_polygon_count": raw_poly_cnt,
        "unique_gat_name_count": len(poly_by_name),
        "multi_part_gats": {k: v for k, v in sorted(poly_by_name.items()) if v > 1},
        "invalid_raw_rings": tuple(invalid_rings),
        "bounds_wgs84": (
            round(min(all_lons), 7),
            round(min(all_lats), 7),
            round(max(all_lons), 7),
            round(max(all_lats), 7),
        ),
        "metric_epsg": metric_epsg,
    }


def archive_mmkh_benchmark(
    src_path: str | Path = DEFAULT_SOURCE_MMKH_KMZ,
    dest_dir: str | Path = DEFAULT_ARCHIVE_DIR,
) -> BenchmarkArchiveManifest:
    """Copy `final_gat_mmkh.kmz` read-only into versioned reference storage and verify hash."""
    src = Path(src_path)
    src_size = ensure_non_empty_file(src)
    src_sha = compute_file_sha256(src).upper()

    out_dir = Path(dest_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest_kmz = out_dir / ARCHIVE_FILENAME
    manifest_path = out_dir / ARCHIVE_MANIFEST_FILENAME

    reused_existing = False
    if dest_kmz.exists():
        existing_sha = compute_file_sha256(dest_kmz).upper()
        if existing_sha != src_sha:
            raise ValueError(
                f"Existing benchmark archive hash {existing_sha} differs from source {src_sha}; "
                "refusing silent overwrite to protect historical reference."
            )
        reused_existing = True
    else:
        shutil.copy2(src, dest_kmz)

    # Mandatory read-back hash & size verification
    archived_size = ensure_non_empty_file(dest_kmz)
    archived_sha = compute_file_sha256(dest_kmz).upper()
    if archived_sha != src_sha or archived_size != src_size:
        raise ValueError(
            f"Archive read-back verification failed: size {archived_size}/{src_size}, sha {archived_sha}/{src_sha}"
        )

    meta = _inspect_kmz_raw(dest_kmz)
    now_utc = datetime.now(timezone.utc)
    payload = {
        "algorithm_version": BENCHMARK_LOADER_VERSION,
        "original_source_path": str(src),
        "archived_kmz_path": str(dest_kmz),
        "file_size_bytes": archived_size,
        "sha256": archived_sha,
        "zip_entries": list(meta["zip_entries"]),
        "source_crs": "EPSG:4326",
        "interpreted_crs": "EPSG:4326",
        "target_metric_epsg": meta["metric_epsg"],
        "reference_type": "MANUAL_VISUAL_KMZ",
        "verification_status": "UNVERIFIED_VISUAL_REFERENCE_NOT_RTK",
        "placemark_count": meta["placemark_count"],
        "named_placemark_count": meta["named_placemark_count"],
        "unnamed_placemark_count": meta["unnamed_placemark_count"],
        "raw_polygon_count": meta["raw_polygon_count"],
        "unique_gat_name_count": meta["unique_gat_name_count"],
        "multi_part_gats": meta["multi_part_gats"],
        "invalid_raw_rings": [[g, r] for g, r in meta["invalid_raw_rings"]],
        "bounds_wgs84": list(meta["bounds_wgs84"]),
        "archived_at_utc": now_utc.isoformat(),
        "immutable_policy": "Original KMZ is archived unmodified; cleaning occurs strictly in memory.",
    }
    manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return BenchmarkArchiveManifest(
        original_source_path=str(src),
        archived_kmz_path=dest_kmz,
        manifest_json_path=manifest_path,
        file_size_bytes=archived_size,
        sha256=archived_sha,
        zip_entries=meta["zip_entries"],
        source_crs="EPSG:4326",
        interpreted_crs="EPSG:4326",
        target_metric_epsg=meta["metric_epsg"],
        reference_type="MANUAL_VISUAL_KMZ",
        verification_status="UNVERIFIED_VISUAL_REFERENCE_NOT_RTK",
        placemark_count=meta["placemark_count"],
        named_placemark_count=meta["named_placemark_count"],
        unnamed_placemark_count=meta["unnamed_placemark_count"],
        raw_polygon_count=meta["raw_polygon_count"],
        unique_gat_name_count=meta["unique_gat_name_count"],
        multi_part_gats=meta["multi_part_gats"],
        invalid_raw_rings=meta["invalid_raw_rings"],
        bounds_wgs84=meta["bounds_wgs84"],
        archived_at_utc=now_utc,
        reused_existing_archive=reused_existing,
    )


def load_clean_mmkh_benchmark(
    kmz_path: str | Path,
    raw_dataset: RawVillageDataset,
    *,
    outlier_shift_threshold_m: float = 150.0,
) -> CleanBenchmarkDataset:
    """Parse archived benchmark KMZ read-only, deduplicate Gats, and isolate extreme outliers."""
    kmz = Path(kmz_path)
    ensure_non_empty_file(kmz)
    kmz_sha = compute_file_sha256(kmz).upper()
    srid = int(raw_dataset.resolved_metric_epsg)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{srid}", always_xy=True)

    with zipfile.ZipFile(kmz, "r") as zf:
        kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
        raw_xml = zf.read(kml_names[0])

    root = ET.fromstring(raw_xml)
    raw_by_gat = {p.gat_no.strip(): p for p in raw_dataset.parcels}

    candidates: dict[str, list[tuple[Polygon, bool, str | None]]] = {}
    unnamed: list[Polygon] = []
    invalid_raw_gats: list[tuple[str, str]] = []

    for pm in root.findall(".//{*}Placemark"):
        raw_name = (pm.findtext("{*}name", default="") or "").strip()
        gat_clean = _normalize_gat_name(raw_name) if raw_name else ""
        for poly_el in pm.findall(".//{*}Polygon"):
            outer_el = poly_el.find(".//{*}outerBoundaryIs/{*}LinearRing/{*}coordinates")
            if outer_el is None or not outer_el.text:
                outer_el = poly_el.find("{*}coordinates")
            ext_pts = _parse_kml_coords(outer_el.text if outer_el is not None else None)
            if len(ext_pts) < 4:
                continue
            holes = []
            for ie in poly_el.findall(".//{*}innerBoundaryIs/{*}LinearRing/{*}coordinates"):
                hp = _parse_kml_coords(ie.text)
                if len(hp) >= 4:
                    holes.append(hp)
            p_wgs = Polygon(ext_pts, holes if holes else None)
            p_utm = _reproject_geom(to_utm, p_wgs)
            was_invalid = not p_utm.is_valid
            val_msg = explain_validity(p_utm) if was_invalid else None
            if was_invalid:
                invalid_raw_gats.append((gat_clean or "UNNAMED", val_msg or "INVALID"))
                p_utm = _extract_dominant_polygon(make_valid(p_utm))
            if not isinstance(p_utm, Polygon) or p_utm.is_empty or p_utm.area < 2.0:
                continue
            p_utm = orient(p_utm, sign=1.0)
            if gat_clean:
                candidates.setdefault(gat_clean, []).append((p_utm, was_invalid, val_msg))
            else:
                unnamed.append(p_utm)

    clean_by_gat: dict[str, CleanBenchmarkParcel] = {}
    dups_resolved: list[str] = []
    outliers: list[tuple[str, float]] = []

    for gat_no, entries in sorted(candidates.items()):
        if len(entries) > 1:
            dups_resolved.append(gat_no)
            if gat_no in raw_by_gat:
                raw_c = raw_by_gat[gat_no].geom_utm.centroid
                chosen_geom, was_inv, val_msg = min(entries, key=lambda it: it[0].centroid.distance(raw_c))
            else:
                chosen_geom, was_inv, val_msg = max(entries, key=lambda it: it[0].area)
        else:
            chosen_geom, was_inv, val_msg = entries[0]

        shift_m: float | None = None
        is_outlier = False
        if gat_no in raw_by_gat:
            shift_m = round(float(chosen_geom.centroid.distance(raw_by_gat[gat_no].geom_utm.centroid)), 3)
            if shift_m > outlier_shift_threshold_m:
                is_outlier = True
                outliers.append((gat_no, shift_m))

        clean_by_gat[gat_no] = CleanBenchmarkParcel(
            gat_no=gat_no,
            raw_part_count=len(entries),
            was_invalid_raw=was_inv,
            validity_note_raw=val_msg,
            geom_utm=chosen_geom,
            centroid_shift_vs_raw_m=shift_m,
            is_extreme_outlier=is_outlier,
        )

    return CleanBenchmarkDataset(
        kmz_path=kmz,
        kmz_sha256=kmz_sha,
        metric_epsg=srid,
        clean_by_gat=clean_by_gat,
        unnamed_polygons_utm=tuple(unnamed),
        duplicate_gats_resolved=tuple(sorted(dups_resolved)),
        invalid_raw_gats=tuple(invalid_raw_gats),
        extreme_outliers=tuple(sorted(outliers, key=lambda x: -x[1])),
    )


def extract_mmkh_junction_correspondences(
    benchmark: CleanBenchmarkDataset,
    raw_dataset: RawVillageDataset,
    graph: VillagePlanarGraph,
    *,
    min_shared_gats: int = 3,
    max_corner_spread_m: float = 3.5,
    max_shift_m: float = 150.0,
) -> list[BenchmarkCorrespondence]:
    """Extract homologous multi-Gat boundary junctions matching `RAW_BHUNAKSHA` vs benchmark KMZ.

    Strictly returns visual non-RTK correspondences (`source='BENCHMARK_KMZ'`, `constraint_tier='SOFT'`)
    and excludes any Gat flagged as an extreme centroid outlier (such as `Gat 62`).
    """
    pid_to_gat = {p.parcel_id: p.gat_no.strip() for p in raw_dataset.parcels}
    all_x = [v.x for v in graph.vertices]
    all_y = [v.y for v in graph.vertices]
    if not all_x:
        return []
    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)

    # Precompute exterior ring vertices per valid non-outlier benchmark Gat polygon
    bench_verts: dict[str, np.ndarray] = {}
    for gno, b_parcel in benchmark.clean_by_gat.items():
        if b_parcel.is_extreme_outlier:
            continue
        coords = np.asarray(b_parcel.geom_utm.exterior.coords, dtype=np.float64)[:-1]
        if len(coords) >= 3:
            bench_verts[gno] = coords

    correspondences: list[BenchmarkCorrespondence] = []
    seen_targets: list[tuple[float, float]] = []

    for v in graph.vertices:
        gats = tuple(sorted({pid_to_gat[pid] for pid in v.incident_parcel_ids if pid in pid_to_gat}))
        if len(gats) < min_shared_gats:
            continue
        if any(g not in bench_verts for g in gats):
            continue

        # Locate shared corner cluster across all matching benchmark Gat polygons (minimizing cluster diameter)
        anchor_pts = bench_verts[gats[0]]
        best_cluster: np.ndarray | None = None
        best_spread = float("inf")
        for pt0 in anchor_pts:
            chosen = [pt0]
            max_d = 0.0
            for g_other in gats[1:]:
                pts_other = bench_verts[g_other]
                dists = np.hypot(pts_other[:, 0] - pt0[0], pts_other[:, 1] - pt0[1])
                idx_min = int(np.argmin(dists))
                d_min = float(dists[idx_min])
                if d_min > max_d:
                    max_d = d_min
                chosen.append(pts_other[idx_min])
            if max_d < best_spread:
                best_spread = max_d
                best_cluster = np.vstack(chosen)

        if best_cluster is None or best_spread > max_corner_spread_m:
            continue

        tgt_x = float(np.mean(best_cluster[:, 0]))
        tgt_y = float(np.mean(best_cluster[:, 1]))
        shift_m = float(math.hypot(tgt_x - v.x, tgt_y - v.y))
        if shift_m > max_shift_m:
            continue

        # Guard against near-identical duplicate junctions (< 2 m apart)
        if any(math.hypot(tgt_x - sx, tgt_y - sy) < 2.0 for sx, sy in seen_targets):
            continue
        seen_targets.append((tgt_x, tgt_y))

        gx = min(2, max(0, int((v.x - min_x) / span_x * 3.0)))
        gy = min(2, max(0, int((v.y - min_y) / span_y * 3.0)))
        stratum = f"S_{gx}_{gy}"
        cid = hashlib.sha256(
            f"MMKH:{raw_dataset.village_code}:{','.join(gats)}:{v.x:.3f},{v.y:.3f}".encode("utf-8")
        ).hexdigest()[:16]
        conf = max(0.35, min(0.92, round(0.92 - 0.12 * best_spread, 4)))

        correspondences.append(
            BenchmarkCorrespondence(
                corr_id=cid,
                gat_nos=gats,
                orig_x=round(float(v.x), 4),
                orig_y=round(float(v.y), 4),
                target_x=round(tgt_x, 4),
                target_y=round(tgt_y, 4),
                shift_m=round(shift_m, 3),
                corner_spread_m=round(best_spread, 3),
                stratum_id=stratum,
                source="BENCHMARK_KMZ",
                constraint_tier="SOFT",
                horizontal_accuracy_m=3.0,
                confidence=conf,
            )
        )

    return correspondences
