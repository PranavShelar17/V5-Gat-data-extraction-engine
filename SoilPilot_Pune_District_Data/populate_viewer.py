import sqlite3
import re
from baramati_village_mapping import BARAMATI_VILLAGE_NAMES

db = r'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
conn = sqlite3.connect(db)
c = conn.cursor()
c.execute('''
    SELECT v.village_name, v.village_code 
    FROM villages v 
    JOIN talukas t ON v.taluka_id = t.taluka_id 
    WHERE t.taluka_code = '13'
    ORDER BY v.village_name
''')
villages = c.fetchall()
conn.close()

opts = []
for vname_mr, vcode in villages:
    en_name = BARAMATI_VILLAGE_NAMES.get(str(vcode), vname_mr)
    selected = ' selected' if en_name == 'Ambi_Budruk' else ''
    opts.append(f'          <option value="Baramati/{en_name}"{selected}>{en_name} ({vname_mr})</option>')

opt_str = '\n'.join(opts)

html_file = r'SoilPilot_Pune_District_Data/view_cadastral_map.html'
with open(html_file, 'r', encoding='utf-8') as f:
    content = f.read()

pattern = r'<optgroup label="Baramati Taluka \(117 Villages\)">.*?</optgroup>'
replacement = f'<optgroup label="Baramati Taluka (117 Villages)">\n{opt_str}\n        </optgroup>'

content = re.sub(pattern, replacement, content, flags=re.DOTALL)
with open(html_file, 'w', encoding='utf-8') as f:
    f.write(content)

print(f"Successfully populated all {len(villages)} Baramati villages in view_cadastral_map.html!")
