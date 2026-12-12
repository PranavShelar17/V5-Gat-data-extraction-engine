"""Multi-format geospatial readers (KML, KMZ, GeoJSON, Shapefile, GPKG, TIFF metadata)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import zipfile

import defusedxml.ElementTree as ET
import pyogrio
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.ops import unary_union
import tifffile

from app.ingestion.base import (
    RawFeatureRecord,
    SourceFileError,
    SourceMetadata,
    compute_file_sha256,
    ensure_non_empty_file,
)


def _parse_kml_coords(coord_text: str | None) -> list[tuple[float, float]]:
    if not coord_text:
        return []
    pts: list[tuple[float, float]] = []
    for token in coord_text.strip().split():
        parts = token.split(",")
        if len(parts) >= 2:
            pts.append((float(parts[0]), float(parts[1])))
    return pts


def _extract_kml_geometry(elem: Any):
    polygons: list[Polygon] = []
    for poly_el in elem.findall(".//{*}Polygon"):
        outer_el = poly_el.find(".//{*}outerBoundaryIs/{*}LinearRing/{*}coordinates")
        outer = _parse_kml_coords(outer_el.text if outer_el is not None else None)
        if len(outer) < 4:
            continue
        holes = []
        for inner_el in poly_el.findall(".//{*}innerBoundaryIs/{*}LinearRing/{*}coordinates"):
            hole = _parse_kml_coords(inner_el.text)
            if len(hole) >= 4:
                holes.append(hole)
        polygons.append(Polygon(outer, holes))
    if not polygons:
        return None
    if len(polygons) == 1:
        return polygons[0]
    return MultiPolygon(polygons) if all(p.is_valid for p in polygons) else unary_union(polygons)


def read_kml_or_kmz(
    path: Path,
    default_village_giscode: str = "MANUAL_KML",
    default_village_name: str = "UnknownVillage",
    taluka_code: str = "13",
    taluka_name: str = "Baramati",
    source_authority: str = "MANUAL_BENCHMARK",
    stage: str = "RAW_BHUNAKSHA",
    limit: int | None = None,
) -> tuple[SourceMetadata, list[RawFeatureRecord]]:
    """Read OGC KML 2.2 (EPSG:4326 per spec) or zipped KMZ safely with defusedxml."""
    size = ensure_non_empty_file(path)
    sha256 = compute_file_sha256(path)
    suffix = path.suffix.lower()

    if suffix == ".kmz":
        with zipfile.ZipFile(path, "r") as zf:
            kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
            if not kml_names:
                raise SourceFileError(f"KMZ archive contains no .kml entry: {path}")
            raw_xml = zf.read(kml_names[0])
        fmt = "KMZ"
    elif suffix == ".kml":
        raw_xml = path.read_bytes()
        fmt = "KML"
    else:
        raise SourceFileError(f"Expected .kml or .kmz, got {path}")

    root = ET.fromstring(raw_xml)
    placemarks = root.findall(".//{*}Placemark")
    records: list[RawFeatureRecord] = []

    for idx, pm in enumerate(placemarks):
        if limit is not None and idx >= limit:
            break
        name_el = pm.find("{*}name")
        raw_name = (name_el.text or "").strip() if name_el is not None else ""
        attrs: dict[str, str] = {}
        for sd in pm.findall(".//{*}SimpleData"):
            k = sd.attrib.get("name")
            if k:
                attrs[k.lower()] = (sd.text or "").strip()
        for dt in pm.findall(".//{*}Data"):
            k = dt.attrib.get("name")
            val_el = dt.find("{*}value")
            if k:
                attrs[k.lower()] = (val_el.text or "").strip() if val_el is not None else ""

        gat_no = attrs.get("gat_no") or attrs.get("gat") or raw_name or None
        vcode = attrs.get("giscode") or default_village_giscode
        vname = attrs.get("village_name") or default_village_name
        geom = _extract_kml_geometry(pm)

        records.append(
            RawFeatureRecord(
                source_feature_ref=f"{fmt.lower()}:placemark:{idx}",
                village_giscode=vcode,
                village_code=attrs.get("village_code") or vcode,
                village_name_en=vname,
                village_name_mr=None,
                taluka_code=taluka_code,
                taluka_name=taluka_name,
                district_code="27",
                district_name="Pune",
                state_code="27",
                state_name="Maharashtra",
                gat_no=gat_no,
                survey_no=attrs.get("survey_no") or gat_no,
                plot_id=attrs.get("plot_id"),
                parcel_kind=attrs.get("parcel_kind") or "SQLITE_GAT",
                recorded_area_ha=None,
                pot_kharaba_ha=None,
                legacy_sqlite_field_id=None,
                source_crs="EPSG:4326",  # OGC KML 2.2 mandates WGS84 lon/lat
                legacy_wkt_crs_hint=None,
                raw_geometry=geom,
                source_authority=source_authority,
                stage=stage,
            )
        )

    meta = SourceMetadata(
        source_path=str(path.resolve()),
        source_filename=path.name,
        source_format=fmt,
        file_size_bytes=size,
        sha256=sha256,
        declared_crs="EPSG:4326",
        extra_meta={"placemark_count": len(placemarks)},
    )
    return meta, records


def read_geojson_explicit(
    path: Path,
    default_village_giscode: str = "GEOJSON_DEFAULT",
    default_village_name: str = "UnknownVillage",
    limit: int | None = None,
) -> tuple[SourceMetadata, list[RawFeatureRecord]]:
    """Read GeoJSON without blindly assuming CRS if an explicit 'crs' block exists or is missing."""
    size = ensure_non_empty_file(path)
    sha256 = compute_file_sha256(path)
    payload = json.loads(path.read_text(encoding="utf-8"))

    declared_crs: str | None = None
    crs_block = payload.get("crs")
    if isinstance(crs_block, dict):
        props = crs_block.get("properties") or {}
        if isinstance(props, dict) and props.get("name"):
            declared_crs = str(props["name"])

    if declared_crs is None:
        # RFC 7946 default is WGS84 only when no CRS block overrides it; record explicitly
        info = pyogrio.read_info(path)
        declared_crs = info.get("crs") or None

    features = payload.get("features") or []
    records: list[RawFeatureRecord] = []
    for idx, feat in enumerate(features):
        if limit is not None and idx >= limit:
            break
        props = feat.get("properties") or {}
        geom_obj = feat.get("geometry")
        geom = shape(geom_obj) if geom_obj is not None else None
        gat_no = props.get("gat_no") or props.get("GAT_NO") or props.get("pin")
        vcode = str(props.get("giscode") or props.get("village_code") or default_village_giscode)
        vname = str(props.get("village_name") or props.get("VILLAGE") or default_village_name)
        records.append(
            RawFeatureRecord(
                source_feature_ref=f"geojson:feature:{idx}",
                village_giscode=vcode,
                village_code=str(props.get("village_code") or vcode),
                village_name_en=vname,
                village_name_mr=None,
                taluka_code=str(props.get("taluka_code") or "13"),
                taluka_name=str(props.get("taluka_name") or "Baramati"),
                district_code="27",
                district_name="Pune",
                state_code="27",
                state_name="Maharashtra",
                gat_no=str(gat_no) if gat_no is not None else None,
                survey_no=str(props.get("survey_no") or gat_no or ""),
                plot_id=props.get("plot_id"),
                parcel_kind=str(props.get("parcel_kind") or "SQLITE_GAT"),
                recorded_area_ha=None,
                pot_kharaba_ha=None,
                legacy_sqlite_field_id=None,
                source_crs=declared_crs,
                legacy_wkt_crs_hint=None,
                raw_geometry=geom,
                source_authority="AUTHORITATIVE_VECTOR",
                stage="RAW_BHUNAKSHA",
            )
        )

    meta = SourceMetadata(
        source_path=str(path.resolve()),
        source_filename=path.name,
        source_format="GEOJSON",
        file_size_bytes=size,
        sha256=sha256,
        declared_crs=declared_crs,
        extra_meta={"feature_count": len(features)},
    )
    return meta, records


def read_ogr_vector(
    path: Path,
    layer: str | None = None,
    default_village_giscode: str = "OGR_DEFAULT",
    default_village_name: str = "UnknownVillage",
    limit: int | None = None,
) -> tuple[SourceMetadata, list[RawFeatureRecord]]:
    """Read Shapefile (.shp) or GeoPackage (.gpkg) safely via pyogrio (GDAL/OGR)."""
    size = ensure_non_empty_file(path)
    sha256 = compute_file_sha256(path)
    suffix = path.suffix.lower()
    fmt = "SHAPEFILE" if suffix == ".shp" else "GPKG"

    info = pyogrio.read_info(path, layer=layer)
    declared_crs = info.get("crs") or None
    _, _, geometries, fields = pyogrio.raw.read(path, layer=layer, max_features=limit)

    field_names = list(info.get("fields", []))
    from shapely import from_wkb

    records: list[RawFeatureRecord] = []
    n_rows = len(geometries)
    for idx in range(n_rows):
        row_attrs = {
            str(field_names[col_i]).lower(): fields[col_i][idx]
            for col_i in range(len(field_names))
        }
        wkb = geometries[idx]
        geom = from_wkb(wkb) if wkb is not None else None
        gat_no = row_attrs.get("gat_no") or row_attrs.get("pin")
        vcode = str(row_attrs.get("giscode") or row_attrs.get("village_code") or default_village_giscode)
        vname = str(row_attrs.get("village_name") or default_village_name)
        records.append(
            RawFeatureRecord(
                source_feature_ref=f"{fmt.lower()}:fid:{idx}",
                village_giscode=vcode,
                village_code=str(row_attrs.get("village_code") or vcode),
                village_name_en=vname,
                village_name_mr=None,
                taluka_code=str(row_attrs.get("taluka_code") or "13"),
                taluka_name=str(row_attrs.get("taluka_name") or "Baramati"),
                district_code="27",
                district_name="Pune",
                state_code="27",
                state_name="Maharashtra",
                gat_no=str(gat_no) if gat_no is not None else None,
                survey_no=str(row_attrs.get("survey_no") or gat_no or ""),
                plot_id=row_attrs.get("plot_id"),
                parcel_kind=str(row_attrs.get("parcel_kind") or "SQLITE_GAT"),
                recorded_area_ha=None,
                pot_kharaba_ha=None,
                legacy_sqlite_field_id=None,
                source_crs=declared_crs,
                legacy_wkt_crs_hint=None,
                raw_geometry=geom,
                source_authority="AUTHORITATIVE_VECTOR",
                stage="RAW_BHUNAKSHA",
            )
        )

    meta = SourceMetadata(
        source_path=str(path.resolve()),
        source_filename=path.name,
        source_format=fmt,
        file_size_bytes=size,
        sha256=sha256,
        declared_crs=declared_crs,
        extra_meta={"driver": info.get("driver"), "features_read": n_rows},
    )
    return meta, records


def read_tiff_metadata(path: Path) -> SourceMetadata:
    """Inspect GeoTIFF / TIFF raster metadata and GeoKeys safely without loading full imagery into DB."""
    size = ensure_non_empty_file(path)
    sha256 = compute_file_sha256(path)
    with tifffile.TiffFile(path) as tif:
        page = tif.pages[0]
        tags = {t.name: t.value for t in page.tags.values()}
        geo_keys = tags.get("GeoKeyDirectoryTag")
        pixel_scale = tags.get("ModelPixelScaleTag")
        tiepoint = tags.get("ModelTiepointTag")
        epsg_guess: str | None = None
        if geo_keys is not None and len(geo_keys) >= 4:
            # GeoKeyDirectoryTag quads: [KeyID, TIFFTagLocation, Count, Value_Offset]
            for i in range(4, len(geo_keys) - 3, 4):
                key_id, loc, _, val = geo_keys[i : i + 4]
                if loc == 0 and key_id in (2048, 3072) and val not in (0, 32767):
                    epsg_guess = f"EPSG:{int(val)}"
                    break

    return SourceMetadata(
        source_path=str(path.resolve()),
        source_filename=path.name,
        source_format="TIFF",
        file_size_bytes=size,
        sha256=sha256,
        declared_crs=epsg_guess,
        extra_meta={
            "width_px": int(page.imagewidth),
            "height_px": int(page.imagelength),
            "dtype": str(page.dtype),
            "pixel_scale": [float(x) for x in pixel_scale] if pixel_scale is not None else None,
            "model_tiepoint": [float(x) for x in tiepoint] if tiepoint is not None else None,
        },
    )
