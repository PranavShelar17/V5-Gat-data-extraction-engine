"""Shared geospatial, satellite tile caching, WKT/KML parsing, and projection helpers."""

import io
import math
import os
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import numpy as np
import requests
from PIL import Image
from pyproj import Transformer

AI_ROOT = r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
TILE_CACHE_DIR = os.path.join(AI_ROOT, "data_cache", "tiles")
DEFAULT_DB_PATH = r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"

# Baramati / Pune District lies cleanly inside UTM Zone 43N (EPSG:32643)
TO_UTM43N = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)
FROM_UTM43N = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)


def deg2tile(lat_deg: float, lon_deg: float, zoom: int) -> tuple[int, int]:
    """Converts WGS84 latitude/longitude into Web Mercator tile indices (x, y)."""
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile


def tile2deg(xtile: float, ytile: float, zoom: int) -> tuple[float, float]:
    """Converts Web Mercator tile indices to top-left WGS84 (lat, lon)."""
    n = 2.0 ** zoom
    lon_deg = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1.0 - 2.0 * ytile / n)))
    return math.degrees(lat_rad), lon_deg


def _lat_to_merc_y(lat_deg: float) -> float:
    return math.log(math.tan(math.pi / 4.0 + math.radians(lat_deg) / 2.0))


def _merc_y_to_lat(merc_y: float) -> float:
    return math.degrees(2.0 * math.atan(math.exp(merc_y)) - math.pi / 2.0)


@dataclass
class SatellitePatch:
    """Georeferenced RGB satellite mosaic backed by exact Web Mercator tile bounds."""

    image: np.ndarray | None
    tl_lon: float
    tl_lat: float
    br_lon: float
    br_lat: float
    zoom: int

    def __post_init__(self) -> None:
        self._h, self._w = self.image.shape[:2]

    @property
    def height(self) -> int:
        return self._h

    @property
    def width(self) -> int:
        return self._w

    @property
    def meters_per_pixel(self) -> float:
        mid_lat = 0.5 * (self.tl_lat + self.br_lat)
        return 156543.03392 * math.cos(math.radians(mid_lat)) / (2.0 ** self.zoom)

    def lonlat_to_px(self, lon: float, lat: float) -> tuple[float, float]:
        """Projects WGS84 (lon, lat) to continuous image pixel coordinates (x, y)."""
        x = (lon - self.tl_lon) / (self.br_lon - self.tl_lon) * self.width
        ym_top = _lat_to_merc_y(self.tl_lat)
        ym_bot = _lat_to_merc_y(self.br_lat)
        ym_val = _lat_to_merc_y(lat)
        y = (ym_top - ym_val) / (ym_top - ym_bot) * self.height
        return x, y

    def px_to_lonlat(self, px: float, py: float) -> tuple[float, float]:
        """Inverse-projects pixel coordinates (x, y) back to WGS84 (lon, lat)."""
        lon = self.tl_lon + (px / self.width) * (self.br_lon - self.tl_lon)
        ym_top = _lat_to_merc_y(self.tl_lat)
        ym_bot = _lat_to_merc_y(self.br_lat)
        ym_val = ym_top - (py / self.height) * (ym_top - ym_bot)
        return lon, _merc_y_to_lat(ym_val)


def _fetch_single_tile(x: int, y: int, z: int, cache_dir: str) -> tuple[int, int, Image.Image | None]:
    os.makedirs(cache_dir, exist_ok=True)
    tile_path = os.path.join(cache_dir, f"g_s_{z}_{x}_{y}.jpg")
    if os.path.exists(tile_path) and os.path.getsize(tile_path) > 500:
        try:
            with Image.open(tile_path) as im:
                return x, y, im.convert("RGB")
        except Exception:
            pass

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    for server in ("mt1", "mt0", "mt2", "mt3"):
        url = f"https://{server}.google.com/vt/lyrs=s&x={x}&y={y}&z={z}"
        try:
            resp = requests.get(url, headers=headers, timeout=12)
            if resp.status_code == 200 and len(resp.content) > 500:
                im = Image.open(io.BytesIO(resp.content)).convert("RGB")
                im.save(tile_path, format="JPEG", quality=95)
                return x, y, im
        except Exception:
            continue
    return x, y, None


def download_satellite_patch(
    min_lon: float,
    min_lat: float,
    max_lon: float,
    max_lat: float,
    zoom: int = 18,
    cache_dir: str = TILE_CACHE_DIR,
    max_workers: int = 12,
) -> SatellitePatch:
    """Downloads and caches Google Satellite tiles for a bounding box."""
    x_a, y_a = deg2tile(max_lat, min_lon, zoom)
    x_b, y_b = deg2tile(min_lat, max_lon, zoom)
    x_start, x_end = min(x_a, x_b), max(x_a, x_b)
    y_start, y_end = min(y_a, y_b), max(y_a, y_b)

    width = (x_end - x_start + 1) * 256
    height = (y_end - y_start + 1) * 256
    mosaic = Image.new("RGB", (width, height))

    tasks = [(x, y) for x in range(x_start, x_end + 1) for y in range(y_start, y_end + 1)]
    missing = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [pool.submit(_fetch_single_tile, x, y, zoom, cache_dir) for x, y in tasks]
        for fut in as_completed(futs):
            tx, ty, tile_im = fut.result()
            if tile_im is not None:
                mosaic.paste(tile_im, ((tx - x_start) * 256, (ty - y_start) * 256))
            else:
                missing += 1

    if missing > 0:
        print(f"  [Warn] {missing}/{len(tasks)} satellite tiles failed to download.")

    tl_lat, tl_lon = tile2deg(x_start, y_start, zoom)
    br_lat, br_lon = tile2deg(x_end + 1, y_end + 1, zoom)
    return SatellitePatch(
        image=np.array(mosaic, dtype=np.uint8),
        tl_lon=tl_lon,
        tl_lat=tl_lat,
        br_lon=br_lon,
        br_lat=br_lat,
        zoom=zoom,
    )


def parse_wkt_rings(geom_wkt: str) -> list[list[tuple[float, float]]]:
    """Parses WKT POLYGON or MULTIPOLYGON into a list of (lon, lat) rings via shapely."""
    if not geom_wkt:
        return []
    from shapely import wkt as shapely_wkt

    geom = shapely_wkt.loads(geom_wkt)
    if geom.geom_type == "MultiPolygon":
        # Keep dominant parcel part cleanly so 1-to-1 Gat record integrity holds
        geom = max(geom.geoms, key=lambda g: g.area)
    if geom.geom_type != "Polygon" or geom.is_empty:
        return []
    rings = [list(geom.exterior.coords)]
    for interior in geom.interiors:
        rings.append(list(interior.coords))
    return rings


def load_kmz_polygons(kmz_path: str) -> list[dict]:
    """Loads polygons from a KMZ archive's doc.kml into dictionaries with rings."""
    with zipfile.ZipFile(kmz_path) as zf:
        kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
        if not kml_names:
            raise FileNotFoundError(f"No .kml file inside {kmz_path}")
        root = ET.fromstring(zf.open(kml_names[0]).read())

    ns = {"kml": "http://www.opengis.net/kml/2.2"}
    records = []
    for pm in root.findall(".//kml:Placemark", ns):
        name_el = pm.find("kml:name", ns)
        label = name_el.text.strip() if name_el is not None and name_el.text else ""
        outer_rings = []
        for poly in pm.findall(".//kml:Polygon", ns):
            coord_el = poly.find(".//kml:outerBoundaryIs//kml:coordinates", ns)
            if coord_el is None or not coord_el.text:
                coord_el = poly.find(".//kml:coordinates", ns)
            if coord_el is not None and coord_el.text:
                pts = []
                for tok in coord_el.text.strip().split():
                    parts = tok.split(",")
                    if len(parts) >= 2:
                        pts.append((float(parts[0]), float(parts[1])))
                if len(pts) >= 4:
                    outer_rings.append(pts)
        if outer_rings:
            records.append({"name": label, "rings": outer_rings})
    return records


def load_village_fields(village_code: str, db_path: str = DEFAULT_DB_PATH) -> tuple[str, list[dict]]:
    """Loads untouched raw village fields and co-owners from soilpilot_cadastral.sqlite."""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT village_id, village_name FROM villages WHERE village_code = ?", (village_code,))
    row = cur.fetchone()
    if not row:
        conn.close()
        raise ValueError(f"Village code {village_code} not found in DB")
    vid, vname = row

    cur.execute(
        """
        SELECT o.field_id, o.holder_name, o.khata_no, o.recorded_area
        FROM field_owners o
        JOIN fields f ON o.field_id = f.field_id
        WHERE f.village_id = ?
        ORDER BY o.field_id, o.holder_order
        """,
        (vid,),
    )
    owners: dict[int, list[dict]] = {}
    for fid, hname, khata, rec_area in cur.fetchall():
        owners.setdefault(fid, []).append({"name": hname, "khata": khata, "area": rec_area})

    cur.execute(
        """
        SELECT field_id, gat_no, survey_no, plot_id, area_sqm, recorded_area_ha,
               pot_kharaba_ha, geometry_wkt_wgs84, centroid_lon, centroid_lat
        FROM fields
        WHERE village_id = ?
        ORDER BY CAST(gat_no AS INTEGER), gat_no
        """,
        (vid,),
    )
    fields = []
    for fid, gat, sno, pid, asqm, rha, pkha, wkt, clon, clat in cur.fetchall():
        rings = parse_wkt_rings(wkt)
        if not rings:
            continue
        fields.append(
            {
                "field_id": fid,
                "gat_no": str(gat),
                "survey_no": sno,
                "plot_id": pid,
                "area_sqm": asqm,
                "recorded_area_ha": rha,
                "pot_kharaba_ha": pkha,
                "rings": rings,
                "centroid_lon": clon,
                "centroid_lat": clat,
                "owners": owners.get(fid, []),
            }
        )
    conn.close()
    return vname, fields


def load_all_baramati_owners(db_path: str = DEFAULT_DB_PATH) -> dict[tuple[str, str], dict]:
    """Loads full 7/12 farmer holder lineages and recorded areas keyed by (village_code, gat_no)."""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT v.village_code, f.field_id, f.gat_no, f.survey_no, f.recorded_area_ha
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        JOIN talukas t ON v.taluka_id = t.taluka_id
        WHERE t.taluka_code = '13'
        """
    )
    field_meta: dict[tuple[str, str], dict] = {}
    fid_to_key: dict[int, tuple[str, str]] = {}
    for vcode, fid, gat_no, sno, rec_ha in cur.fetchall():
        key = (str(vcode), str(gat_no))
        fid_to_key[fid] = key
        if key not in field_meta:
            field_meta[key] = {"recorded_area_ha": rec_ha, "survey_no": sno, "owners": []}

    cur.execute(
        """
        SELECT o.field_id, o.holder_name, o.khata_no, o.recorded_area
        FROM field_owners o
        JOIN fields f ON o.field_id = f.field_id
        JOIN villages v ON f.village_id = v.village_id
        JOIN talukas t ON v.taluka_id = t.taluka_id
        WHERE t.taluka_code = '13'
        ORDER BY o.field_id, o.holder_order
        """
    )
    for fid, hname, khata, area in cur.fetchall():
        key = fid_to_key.get(fid)
        if key is not None:
            field_meta[key]["owners"].append({"name": hname, "khata": khata, "area": area})
    conn.close()
    return field_meta


def format_holders_summary(holders: list[dict]) -> tuple[str, str, str, str]:
    """Formats holder records cleanly into (names_joined, khatas_joined, snippet_preview, html_block)."""
    from xml.sax.saxutils import escape as xml_escape

    if not holders:
        return (
            "",
            "",
            "7/12 Landholders: Public / Unlinked",
            "<br/><b>7/12 Landholders:</b> <i>Not listed / Public / Road / River / Unlinked</i>",
        )
    names_list = [str(h["name"]).strip() for h in holders if h.get("name")]
    khatas_list = []
    seen_k = set()
    for h in holders:
        k = str(h.get("khata") or "").strip()
        if k and k not in seen_k:
            seen_k.add(k)
            khatas_list.append(k)
    names_joined = " | ".join(names_list)
    khatas_joined = ", ".join(khatas_list)
    preview = f"7/12 ({len(holders)}): " + "; ".join(names_list[:2]) + (" ..." if len(names_list) > 2 else "")
    h_lines = [
        f"• {xml_escape(str(h['name']))}"
        + (f" (Khata: {xml_escape(str(h['khata']))})" if h.get("khata") else "")
        + (f" - {h['area']} Ha" if h.get("area") else "")
        for h in holders
    ]
    html_block = f"<br/><b>7/12 Landholders ({len(holders)}):</b><br/>" + "<br/>".join(h_lines)
    return names_joined, khatas_joined, preview, html_block
