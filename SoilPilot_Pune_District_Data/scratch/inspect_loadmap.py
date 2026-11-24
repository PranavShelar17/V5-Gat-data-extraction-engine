with open('SoilPilot_Pune_District_Data/scratch/georef.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re

matches = [m.start() for m in re.finditer(r'function loadMap', code)]
for pos in matches:
    start = max(0, pos - 50)
    end = min(len(code), pos + 2500)
    print("=== loadMap SNIPPET ===")
    print(code[start:end])

# Also search for WMS, WFS, GeoJSON, Vector, or tile URLs
print("\n=== LAYER & URL MATCHES ===")
layer_matches = re.findall(r'(?:ol\.layer\.[A-Za-z]+|ol\.source\.[A-Za-z]+|url\s*:\s*[\'"][^\'"]+[\'"])', code)
for lm in layer_matches[:30]:
    print(" ", lm)
