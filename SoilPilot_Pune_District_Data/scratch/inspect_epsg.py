with open('SoilPilot_Pune_District_Data/scratch/georef.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re

matches = [m.start() for m in re.finditer(r'var epsg', code)]
for pos in matches:
    start = max(0, pos - 50)
    end = min(len(code), pos + 200)
    print("--- SNIPPET ---")
    print(code[start:end])
