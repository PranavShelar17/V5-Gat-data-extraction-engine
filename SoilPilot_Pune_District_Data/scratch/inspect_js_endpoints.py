with open('SoilPilot_Pune_District_Data/scratch/georef.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re

endpoints = [
    'ActiveStateList',
    'LevelLabels',
    'count',
    'getExtentGeoref',
    'getPlotInfo',
    'getVVVVExtentGeoref',
    'ListsAfterLevelGeoref',
    'kidelistFromGisCodeMH'
]

for ep in endpoints:
    print(f"\n==================== {ep} ====================")
    matches = [m.start() for m in re.finditer(re.escape(ep), code)]
    for pos in matches:
        start = max(0, pos - 200)
        end = min(len(code), pos + 400)
        print("--- SNIPPET ---")
        print(code[start:end])
