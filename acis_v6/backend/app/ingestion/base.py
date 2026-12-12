"""Shared dataclasses and file integrity helpers for safe V6 ingestion."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
from typing import Any


class SourceFileError(ValueError):
    """Raised when an input file is missing, zero bytes, or unsupported."""


@dataclass(frozen=True)
class SourceMetadata:
    """Captured file provenance before reading or transforming features."""

    source_path: str
    source_filename: str
    source_format: str
    file_size_bytes: int
    sha256: str
    declared_crs: str | None
    extra_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class RawFeatureRecord:
    """Normalized intermediate representation extracted from any supported GIS format."""

    source_feature_ref: str
    village_giscode: str
    village_code: str
    village_name_en: str
    village_name_mr: str | None
    taluka_code: str
    taluka_name: str
    district_code: str
    district_name: str
    state_code: str
    state_name: str
    gat_no: str | None
    survey_no: str | None
    plot_id: str | None
    parcel_kind: str
    recorded_area_ha: float | None
    pot_kharaba_ha: float | None
    legacy_sqlite_field_id: int | None
    source_crs: str | None
    legacy_wkt_crs_hint: str | None
    raw_geometry: Any
    source_authority: str
    stage: str
    owners: list[dict[str, Any]] = field(default_factory=list)


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest using streaming chunks (safe for 120MB+ files)."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_non_empty_file(path: Path) -> int:
    """Guard against missing files and empty/0-byte SQLite hazards."""
    if not path.exists() or not path.is_file():
        raise SourceFileError(f"Source file does not exist: {path}")
    size = path.stat().st_size
    if size <= 0:
        raise SourceFileError(f"Refusing to ingest 0-byte / empty file: {path}")
    return size
