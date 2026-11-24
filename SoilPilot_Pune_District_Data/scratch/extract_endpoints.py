with open('SoilPilot_Pune_District_Data/scratch/georef.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re

# Find all ajax calls or URLs
urls = re.findall(r'[\'"`]([^\'"`]*(?:rest|service|json|jsp|MapInfo|Master)[^\'"`]*)[\'"`]', code, re.IGNORECASE)
print(f"Total matching URLs/endpoints in georef.js: {len(urls)}")
for u in sorted(set(urls)):
    print(" ", u)
