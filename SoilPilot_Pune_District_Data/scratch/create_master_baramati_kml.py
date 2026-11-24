import os

kml_dir = r"C:\Users\Admin\Desktop\gat data\kml of baramati"
kml_files = sorted([f for f in os.listdir(kml_dir) if f.endswith('.kml') and not f.startswith('00_')])

print(f"Total village KMLs to link: {len(kml_files)}")

lines = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<kml xmlns="http://www.opengis.net/kml/2.2">',
    '  <Document>',
    '    <name>Baramati Taluka – All 117 Villages Cadastral (Calibrated)</name>',
    '    <open>1</open>',
    '    <description>Official Cadastral Boundaries for Baramati Taluka, Pune District (WGS84 Ground Calibrated)</description>'
]

for kf in kml_files:
    vname = os.path.splitext(kf)[0].replace('_', ' ')
    lines.append('    <NetworkLink>')
    lines.append(f'      <name>{vname}</name>')
    lines.append('      <visibility>1</visibility>')
    lines.append('      <open>0</open>')
    lines.append('      <Link>')
    lines.append(f'        <href>{kf}</href>')
    lines.append('      </Link>')
    lines.append('    </NetworkLink>')

lines.append('  </Document>')
lines.append('</kml>')

master_path = os.path.join(kml_dir, "00_Baramati_Master_All_Villages.kml")
with open(master_path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print("Created Master KML:", master_path)
