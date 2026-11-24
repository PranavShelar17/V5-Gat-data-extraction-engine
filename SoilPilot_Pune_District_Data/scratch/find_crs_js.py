with open('SoilPilot_Pune_District_Data/scratch/georef.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re

matches = re.findall(r'(?:proj4|ol\.proj|projection|srs|epsg|utm|kalianpur|everest|32643|spatialreference)[^\n;]*', code, re.IGNORECASE)
for m in matches:
    print(m)
