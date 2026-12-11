import math
import os
import sys
import sqlite3

workspace = r"C:\Users\Admin\Desktop\gat data"
db_path = os.path.join(workspace, "SoilPilot_Pune_District_Data", "03_Processed_GIS", "soilpilot_cadastral.sqlite")
target_kml = os.path.join(workspace, "kml of baramati", "New_Aligned_Baramati_Boundaries", "Ambi_Budruk.kml")

# 3 Ground Control Anchors for Ambi Budruk:
# P1: North (Ghumai Devi Mandir): lon = 74.281, lat = 18.290, dx = -30.0m, dy = -10.0m
# P2: South-West (Hotel Yashoda): lon = 74.273, lat = 18.278, dx =  -2.0m, dy = +52.0m
# P3: South-East (Gopal Baug):    lon = 74.281, lat = 18.273, dx = -20.0m, dy =   0.0m

m_lon = 105822.0
m_lat = 110680.0
lon_c = 74.280
lat_c = 18.280

A = [-2.15000000e+01, -2.47363219e-02, -5.31473883e-03]
B = [ 2.75,        -0.0648981,  -0.00531474]

def get_exact_ambi_shift(lon, lat):
    xm = (lon - lon_c) * m_lon
    ym = (lat - lat_c) * m_lat
    dx = A[0] + A[1] * xm + A[2] * ym
    dy = B[0] + B[1] * xm + B[2] * ym
    return dx, dy

def parse_wkt_rings(geom_wkt):
    clean = geom_wkt.strip()
    if clean.startswith("MULTIPOLYGON"):
        clean = clean[12:].strip()
    elif clean.startswith("POLYGON"):
        clean = clean[7:].strip()
    while clean.startswith("(") and clean.endswith(")"):
        depth = 0
        all_enclosed = True
        for i, ch in enumerate(clean[:-1]):
            if ch == "(": depth += 1
            elif ch == ")": depth -= 1
            if depth == 0 and i > 0:
                all_enclosed = False
                break
        if all_enclosed:
            clean = clean[1:-1].strip()
        else:
            break
    rings = []
    in_ring = False
    cur_str = []
    for ch in clean:
        if ch == "(":
            in_ring = True
            cur_str = []
        elif ch == ")":
            in_ring = False
            token_str = "".join(cur_str).strip()
            pts = []
            for token in token_str.split(","):
                p = token.strip().split()
                if len(p) >= 2:
                    try: pts.append((float(p[0]), float(p[1])))
                    except ValueError: pass
            if len(pts) >= 4:
                rings.append(pts)
        elif in_ring:
            cur_str.append(ch)
    if not rings:
        tokens = clean.replace("(", "").replace(")", "").split(",")
        pts = []
        for token in tokens:
            p = token.strip().split()
            if len(p) >= 2:
                try: pts.append((float(p[0]), float(p[1])))
                except ValueError: pass
        if len(pts) >= 4:
            rings.append(pts)
    return rings

conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Preload owners for Ambi Budruk
cur.execute('''
    SELECT o.field_id, o.holder_name, o.khata_no, o.recorded_area
    FROM field_owners o
    JOIN fields f ON o.field_id = f.field_id
    WHERE f.village_id = (SELECT village_id FROM villages WHERE village_code = '272500130317150000')
    ORDER BY o.field_id, o.holder_order
''')
owners_by_field = {}
for fid, hname, khata, rec_a in cur.fetchall():
    if fid not in owners_by_field: owners_by_field[fid] = []
    owners_by_field[fid].append({'name': hname, 'khata': khata, 'area': rec_a})

# Fetch all 424 fields for Ambi Budruk
cur.execute('''
    SELECT f.field_id, f.gat_no, f.survey_no, f.plot_id, f.area_sqm,
           f.recorded_area_ha, f.pot_kharaba_ha, f.geometry_wkt_wgs84,
           f.centroid_lon, f.centroid_lat
    FROM fields f
    WHERE f.village_id = (SELECT village_id FROM villages WHERE village_code = '272500130317150000')
    ORDER BY CAST(f.gat_no AS INTEGER)
''')
fields = cur.fetchall()
conn.close()

print(f"Exporting all {len(fields)} fields for Ambi Budruk with 3-Point Triangulation Model...")

kml_header = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>Ambi_Budruk Aligned Gat Boundaries</name>
    <description>SoilPilot Precision Ground-Calibrated Cadastral Gat Boundaries for Ambi_Budruk (आंबी बुद्रुक), Baramati Taluka, Pune District.</description>
    <Style id="yellowBoundary">
      <LineStyle>
        <color>ff00ffff</color>
        <width>2.5</width>
      </LineStyle>
      <PolyStyle>
        <fill>0</fill>
        <outline>1</outline>
      </PolyStyle>
      <IconStyle>
        <scale>0</scale>
      </IconStyle>
      <LabelStyle>
        <color>00ffffff</color>
        <scale>0</scale>
      </LabelStyle>
      <BalloonStyle>
        <text><![CDATA[
          <div style="font-family: Arial, sans-serif; font-size: 13px; line-height: 1.4;">
            <h3 style="margin: 0 0 6px 0; color: #b8860b;">Gat No: $[name]</h3>
            $[description]
          </div>
        ]]></text>
      </BalloonStyle>
    </Style>
"""

placemarks = []
for fid, gat, sno, pid, asqm, rha, pkha, wkt, clon, clat in fields:
    if not wkt: continue
    rings = parse_wkt_rings(wkt)
    if not rings: continue
    
    calib_rings = []
    for ring in rings:
        calib_ring = []
        for p in ring:
            dx_m, dy_m = get_exact_ambi_shift(p[0], p[1])
            calib_ring.append((p[0] + dx_m / m_lon, p[1] + dy_m / m_lat))
        calib_rings.append(calib_ring)
        
    outer_ring = calib_rings[0]
    outer_coord_str = " ".join(f"{p[0]:.7f},{p[1]:.7f},0" for p in outer_ring)
    
    poly_xml = [f"""      <Polygon>
        <extrude>0</extrude>
        <tessellate>1</tessellate>
        <altitudeMode>clampToGround</altitudeMode>
        <outerBoundaryIs>
          <LinearRing>
            <coordinates>{outer_coord_str}</coordinates>
          </LinearRing>
        </outerBoundaryIs>"""]
    for inner in calib_rings[1:]:
        inner_coord_str = " ".join(f"{p[0]:.7f},{p[1]:.7f},0" for p in inner)
        poly_xml.append(f"""        <innerBoundaryIs>
          <LinearRing>
            <coordinates>{inner_coord_str}</coordinates>
          </LinearRing>
        </innerBoundaryIs>""")
    poly_xml.append("      </Polygon>")
    poly_str = "\n".join(poly_xml)
    
    calc_ha_str = f"{(asqm/10000.0):.4f}" if asqm else "N/A"
    calc_sqm_str = f"{asqm:.2f}" if asqm else "N/A"
    pk_str = f"{pkha:.2f} Ha" if pkha else "0.00 Ha"
    rec_ha_str = f"{rha:.4f} Ha" if rha else "N/A"
    
    holders = owners_by_field.get(fid, [])
    if holders:
        h_lines = []
        for h in holders:
            khata_info = f" (Khata: {h['khata']})" if h['khata'] else ""
            area_info = f" - {h['area']} Ha" if h['area'] else ""
            h_lines.append(f"• {h['name']}{khata_info}{area_info}")
        holders_block = f"<br/><b>7/12 Landholders ({len(holders)} co-owners):</b><br/>" + "<br/>".join(h_lines)
        verif_badge = "<span style='color:green;font-weight:bold;'>✓ VERIFIED</span>"
    else:
        holders_block = "<br/><b>7/12 Landholders:</b> <i>Government / Public / Record Pending</i>"
        verif_badge = "<span style='color:orange;font-weight:bold;'>PARTIALLY VERIFIED</span>"
        
    cdx, cdy = get_exact_ambi_shift(clon, clat)
    shift_dist = math.hypot(cdx, cdy)
    align_badge = f"<span style='color:green;font-weight:bold;'>Triangulated Ground-Matched (Δ={shift_dist:.1f}m)</span>"
    
    pm = f"""    <Placemark>
      <name>{gat}</name>
      <styleUrl>#yellowBoundary</styleUrl>
      <description><![CDATA[
        <b>Village:</b> आंबी बुद्रुक (Ambi_Budruk)<br/>
        <b>Taluka:</b> Baramati<br/>
        <b>District:</b> Pune<br/>
        <b>Gat / Survey Number:</b> {gat}<br/>
        <b>Plot ID:</b> {pid or f'GAT_{gat}'}<br/>
        <b>Calculated Area:</b> {calc_sqm_str} Sq. Mtr. ({calc_ha_str} Ha)<br/>
        <b>Recorded Area:</b> {rec_ha_str}<br/>
        <b>Pot Kharaba:</b> {pk_str}<br/>
        <b>Alignment Status:</b> {align_badge}<br/>
        <b>Verification Status:</b> {verif_badge}<br/>
        {holders_block}
      ]]></description>
{poly_str}
    </Placemark>"""
    placemarks.append(pm)

full_kml = kml_header + "\n".join(placemarks) + "\n  </Document>\n</kml>\n"
with open(target_kml, "w", encoding="utf-8") as f_out:
    f_out.write(full_kml)

print(f"✓ Successfully deployed Ambi_Budruk.kml with 3-Point Triangulation ({len(placemarks)} Gats)!")
