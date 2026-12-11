r"""
Step 7 Per-Gat Exporter: Exports every aligned Gat boundary + full 7/12 landholder metadata into:
  C:\Users\Admin\Desktop\gat data exction as per taluk\Baramati_Aligned_Gat_Data\
      00_Baramati_Master_Aligned_117.kmz    (Master 117-village KMZ with full landholder popups & attributes)
      00_Baramati_117_Village_Index.csv     (Per-village folder, Gat count, area & coverage index)
      00_Baramati_All_Landholders.csv       (248k+ individual 7/12 holder rows mapped to Gat_<no>.kml)
      <Village_EN>\
          00_Gat_Holder_List.csv            (All Gats in this village with KML_File, area & holder names)
          Gat_1.kml, Gat_2.kml, ...         (One KML per Gat No, with polygon + pin + ExtendedData + 7/12 owners)
          _Roads_Rivers_Unnumbered\
              Public_Unnumbered_1.kml, ...  (Official unnumbered WMS roads, rivers, streams, gaothan)
"""

import csv
import glob
import gzip
import json
import os
import re
import shutil
import sys
import time
from collections import defaultdict
from xml.sax.saxutils import escape as xml_escape

from shapely.geometry import Polygon

AI_ROOT = r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
VILLAGES_JSON_DIR = os.path.join(AI_ROOT, "outputs", "baramati_117_villages")
MASTER_KMZ_SRC = r"C:\Users\Admin\Desktop\gat data exction as per taluk\kml of baramati\New_Aligned_Baramati_Boundaries\Baramati_Aligned_Gat_Boundaries.kmz"
OUT_ROOT = r"C:\Users\Admin\Desktop\gat data exction as per taluk\Baramati_Aligned_Gat_Data"

sys.path.insert(0, AI_ROOT)
from geo_utils import format_holders_summary, load_all_baramati_owners  # noqa: E402


def sanitize_gat_filename(gat_no: str) -> str:
    """Converts a Gat number (e.g. '268/A', '64+68') into a safe Windows filename stem."""
    s = str(gat_no).strip()
    s = re.sub(r'[<>:"/\\|?*\s;]+', "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "Unknown"


def natural_gat_sort_key(gat_no: str) -> tuple[int, str]:
    """Natural numeric-first sort key for Gat numbers ('1' < '2' < '10' < '268/A')."""
    m = re.match(r"^(\d+)", str(gat_no).strip())
    return (int(m.group(1)) if m else 9999999, str(gat_no))


def build_gat_kml(
    v_en: str,
    v_mr: str,
    gat_label: str,
    parts: list[dict],
    owner_meta: dict | None,
    is_unnumbered: bool = False,
) -> tuple[str, dict]:
    """Builds a self-contained Google Earth KML with ExtendedData, Snippet, visible pin, and 7/12 owners."""
    display_title = gat_label if is_unnumbered else f"Gat {gat_label}"
    doc_name = xml_escape(f"{display_title} - {v_en} ({v_mr})")
    total_sqm = sum(float(p.get("area_sqm") or 0.0) for p in parts)
    total_ha = total_sqm / 10000.0

    rec_ha = None
    holders = []
    if owner_meta:
        rec_ha = owner_meta.get("recorded_area_ha")
        holders = owner_meta.get("owners", [])
    elif parts and parts[0].get("recorded_area_ha") is not None:
        rec_ha = parts[0].get("recorded_area_ha")

    names_joined, khatas_joined, snippet_prev, holders_html = format_holders_summary(holders)
    rec_str = f"<b>7/12 Recorded Area:</b> {rec_ha:.4f} Ha<br/>" if rec_ha is not None else ""
    rec_attr = f"{rec_ha:.4f}" if rec_ha is not None else ""

    placemarks = []
    label_pins = []
    n_parts = len(parts)
    for idx, ft in enumerate(parts, start=1):
        kind = ft["kind"]
        area_sqm = float(ft.get("area_sqm") or 0.0)
        area_ha = area_sqm / 10000.0
        rings = ft["rings_ll"]
        if not rings or len(rings[0]) < 4:
            continue

        outer_str = " ".join(f"{p[0]},{p[1]},0" for p in rings[0])
        poly_parts = [
            "        <Polygon>\n"
            "          <extrude>0</extrude><tessellate>1</tessellate><altitudeMode>clampToGround</altitudeMode>\n"
            f"          <outerBoundaryIs><LinearRing><coordinates>{outer_str}</coordinates></LinearRing></outerBoundaryIs>"
        ]
        for ir in rings[1:]:
            in_str = " ".join(f"{p[0]},{p[1]},0" for p in ir)
            poly_parts.append(
                f"          <innerBoundaryIs><LinearRing><coordinates>{in_str}</coordinates></LinearRing></innerBoundaryIs>"
            )
        poly_parts.append("        </Polygon>")

        if kind in ("SQLITE_GAT", "USER_MANUAL_BENCHMARK"):
            style_ref = "#yellowGat"
            src_txt = "Official BhuNaksha + AI Ground Aligned" if kind == "SQLITE_GAT" else "Manual Ground-Truth Benchmark (Malegaon Khurd)"
        elif kind == "SPLIT_GAT_RECOVERED":
            style_ref = "#amberSplit"
            src_txt = f"Split Part of Gat {gat_label} (Recovered from Official BhuNaksha WMS)"
        else:
            style_ref = "#cyanPublic"
            src_txt = "Unnumbered Official BhuNaksha WMS Parcel (Road / River / Stream / Public)"

        part_suffix = f" (Part {idx}/{n_parts})" if n_parts > 1 else ""
        pm_name = xml_escape(f"{display_title}{part_suffix}")
        placemarks.append(
            f"""    <Placemark>
      <name>{pm_name}</name>
      <Snippet maxLines="2">{xml_escape(snippet_prev)}</Snippet>
      <styleUrl>{style_ref}</styleUrl>
      <ExtendedData>
        <Data name="Village"><value>{xml_escape(v_en)} ({xml_escape(v_mr)})</value></Data>
        <Data name="Gat_No"><value>{xml_escape(gat_label)}</value></Data>
        <Data name="Aligned_Area_Sqm"><value>{area_sqm:.1f}</value></Data>
        <Data name="Aligned_Area_Ha"><value>{area_ha:.4f}</value></Data>
        <Data name="Recorded_Area_Ha"><value>{rec_attr}</value></Data>
        <Data name="Landholder_Count"><value>{len(holders)}</value></Data>
        <Data name="Khata_Numbers"><value>{xml_escape(khatas_joined)}</value></Data>
        <Data name="Landholders"><value>{xml_escape(names_joined)}</value></Data>
      </ExtendedData>
      <description><![CDATA[
        <b>Village:</b> {xml_escape(v_mr)} ({xml_escape(v_en)})<br/>
        <b>Gat / Label:</b> {xml_escape(display_title)}{xml_escape(part_suffix)}<br/>
        <b>Part Area:</b> {area_sqm:.1f} m² ({area_ha:.4f} Ha)<br/>
        <b>Combined Gat Area:</b> {total_sqm:.1f} m² ({total_ha:.4f} Ha)<br/>
        {rec_str}<b>Source:</b> {xml_escape(src_txt)}<br/>
        {holders_html}
      ]]></description>
{chr(10).join(poly_parts)}
    </Placemark>"""
        )

        try:
            poly_ll = Polygon([(p[0], p[1]) for p in rings[0]], [[(p[0], p[1]) for p in r] for r in rings[1:]])
            rp = poly_ll.representative_point()
            lx, ly = rp.x, rp.y
        except Exception:
            lx = sum(p[0] for p in rings[0]) / len(rings[0])
            ly = sum(p[1] for p in rings[0]) / len(rings[0])

        pin_lbl = xml_escape(f"{display_title}*" if kind == "SPLIT_GAT_RECOVERED" else display_title)
        label_pins.append(
            f"""    <Placemark>
      <name>{pin_lbl}</name>
      <styleUrl>#gatLabelPin</styleUrl>
      <Point><coordinates>{lx:.7f},{ly:.7f},0</coordinates></Point>
    </Placemark>"""
        )

    kml_text = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>{doc_name}</name>
    <open>1</open>
    <Style id="yellowGat">
      <LineStyle><color>ff00ffff</color><width>2.5</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="amberSplit">
      <LineStyle><color>ff00bfff</color><width>2.3</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="cyanPublic">
      <LineStyle><color>ffffff00</color><width>1.8</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="gatLabelPin">
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>ffffffff</color><scale>0.85</scale></LabelStyle>
    </Style>
{chr(10).join(placemarks)}
{chr(10).join(label_pins)}
  </Document>
</kml>
"""
    summary = {
        "total_sqm": round(total_sqm, 2),
        "total_ha": round(total_ha, 4),
        "recorded_ha": rec_attr,
        "holders": holders,
        "names_joined": names_joined,
        "khatas_joined": khatas_joined,
    }
    return kml_text, summary


def main() -> None:
    t0 = time.time()
    print("=" * 72)
    print("EXPORTING PER-GAT KML TREE + 7/12 HOLDER TABLES (117 VILLAGES)")
    print("=" * 72)
    os.makedirs(OUT_ROOT, exist_ok=True)

    owners_lookup = load_all_baramati_owners()
    print(f"Loaded 7/12 holder metadata for {len(owners_lookup):,} official Baramati Gats.")

    gz_files = sorted(glob.glob(os.path.join(VILLAGES_JSON_DIR, "*.json.gz")))
    index_rows = []
    all_holder_rows = []
    tot_gat_files = 0
    tot_unnum_files = 0
    collisions = 0

    for gz_path in gz_files:
        with gzip.open(gz_path, "rt", encoding="utf-8") as gz:
            pkg = json.load(gz)
        au = pkg["audit"]
        v_en, v_mr, v_code = au["village_en"], au["village_mr"], str(au["village_code"])

        v_dir = os.path.join(OUT_ROOT, v_en)
        os.makedirs(v_dir, exist_ok=True)
        for old_f in os.listdir(v_dir):
            if old_f.endswith(".kml"):
                os.remove(os.path.join(v_dir, old_f))
        unnum_dir = os.path.join(v_dir, "_Roads_Rivers_Unnumbered")
        if os.path.isdir(unnum_dir):
            shutil.rmtree(unnum_dir)

        grouped_gats: dict[str, list[dict]] = defaultdict(list)
        unnumbered = []
        for ft in pkg["features"]:
            if ft["kind"] == "UNNUMBERED_WMS_PARCEL":
                unnumbered.append(ft)
            else:
                grouped_gats[str(ft["gat_no"])].append(ft)

        used_stems = set()
        v_gat_count = 0
        v_holder_list_rows = []
        v_total_holder_records = 0

        for gat_no in sorted(grouped_gats.keys(), key=natural_gat_sort_key):
            parts = grouped_gats[gat_no]
            stem = f"Gat_{sanitize_gat_filename(gat_no)}"
            if stem.lower() in used_stems:
                collisions += 1
                suffix = 2
                while f"{stem}_dup{suffix}".lower() in used_stems:
                    suffix += 1
                stem = f"{stem}_dup{suffix}"
            used_stems.add(stem.lower())

            owner_meta = owners_lookup.get((v_code, gat_no))
            kml_filename = f"{stem}.kml"
            kml_str, summ = build_gat_kml(v_en, v_mr, gat_no, parts, owner_meta, is_unnumbered=False)
            with open(os.path.join(v_dir, kml_filename), "w", encoding="utf-8") as f:
                f.write(kml_str)

            v_gat_count += 1
            tot_gat_files += 1
            cats = "+".join(sorted({p["kind"] for p in parts}))
            v_holder_list_rows.append(
                {
                    "Village_EN": v_en,
                    "Village_MR": v_mr,
                    "Village_Code": v_code,
                    "Gat_No": gat_no,
                    "KML_File": kml_filename,
                    "Polygon_Parts": len(parts),
                    "Categories": cats,
                    "Aligned_Area_Sqm": summ["total_sqm"],
                    "Aligned_Area_Ha": summ["total_ha"],
                    "Recorded_Area_Ha": summ["recorded_ha"],
                    "Landholder_Count": len(summ["holders"]),
                    "Khata_Numbers": summ["khatas_joined"],
                    "Landholder_Names": summ["names_joined"],
                }
            )
            for h_idx, h in enumerate(summ["holders"], start=1):
                v_total_holder_records += 1
                all_holder_rows.append(
                    {
                        "Village_EN": v_en,
                        "Village_MR": v_mr,
                        "Village_Code": v_code,
                        "Gat_No": gat_no,
                        "Holder_Order": h_idx,
                        "Landholder_Name": h.get("name") or "",
                        "Khata_No": h.get("khata") or "",
                        "Holder_Recorded_Area_Ha": h.get("area") or "",
                        "Gat_Aligned_Area_Ha": summ["total_ha"],
                        "KML_Relative_Path": f"{v_en}/{kml_filename}",
                    }
                )

        # Write per-village 00_Gat_Holder_List.csv right inside each village folder
        if v_holder_list_rows:
            v_csv_path = os.path.join(v_dir, "00_Gat_Holder_List.csv")
            with open(v_csv_path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(v_holder_list_rows[0].keys()))
                w.writeheader()
                w.writerows(v_holder_list_rows)

        v_unnum_count = 0
        if unnumbered:
            os.makedirs(unnum_dir, exist_ok=True)
            for idx, ft in enumerate(unnumbered, start=1):
                lbl = f"Public_Unnumbered_{idx}"
                kml_str, _ = build_gat_kml(v_en, v_mr, lbl, [ft], None, is_unnumbered=True)
                with open(os.path.join(unnum_dir, f"{lbl}.kml"), "w", encoding="utf-8") as f:
                    f.write(kml_str)
                v_unnum_count += 1
                tot_unnum_files += 1

        index_rows.append(
            {
                "village_en": v_en,
                "village_mr": v_mr,
                "village_code": v_code,
                "folder_path": v_dir,
                "gat_kml_files": v_gat_count,
                "total_7_12_holder_records": v_total_holder_records,
                "unnumbered_kml_files": v_unnum_count,
                "total_polygons": au["total_exported_polygons"],
                "union_area_ha": au["total_union_ha"],
                "cov_after_pct": au.get("cov_after_pct"),
            }
        )

    if os.path.exists(MASTER_KMZ_SRC):
        shutil.copy2(MASTER_KMZ_SRC, os.path.join(OUT_ROOT, "00_Baramati_Master_Aligned_117.kmz"))

    idx_csv = os.path.join(OUT_ROOT, "00_Baramati_117_Village_Index.csv")
    with open(idx_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(index_rows[0].keys()))
        w.writeheader()
        w.writerows(index_rows)

    all_holders_csv = os.path.join(OUT_ROOT, "00_Baramati_All_Landholders.csv")
    with open(all_holders_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(all_holder_rows[0].keys()))
        w.writeheader()
        w.writerows(all_holder_rows)

    print(f"DONE in {time.time() - t0:.1f}s!")
    print(f"  Root folder: {OUT_ROOT}")
    print(f"  Village subfolders: {len(index_rows)} (each has 00_Gat_Holder_List.csv)")
    print(f"  Individual Gat_<no>.kml files: {tot_gat_files:,} (filename collisions={collisions})")
    print(f"  Master Landholder CSV rows: {len(all_holder_rows):,}")
    print(f"  Public/Road/River KML files (_Roads_Rivers_Unnumbered/): {tot_unnum_files:,}")


if __name__ == "__main__":
    main()
