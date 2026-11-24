import requests
import json
import urllib3
urllib3.disable_warnings()

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://mahabhunakasha.mahabhumi.gov.in/27/index.html',
    'Origin': 'https://mahabhunakasha.mahabhumi.gov.in',
    'X-Requested-With': 'XMLHttpRequest'
})

s.get('https://mahabhunakasha.mahabhumi.gov.in/27/index.html', verify=False)

plot_url = 'https://mahabhunakasha.mahabhumi.gov.in/rest/MapInfo/getPlotInfo'
params = {
    'state': '27',
    'giscode': 'RVM2513272500130317880000',
    'plotno': '1',
    'srs': '4326'
}

r = s.post(plot_url, data=params, verify=False)
data = r.json()

with open('SoilPilot_Pune_District_Data/scratch/plot_1_info.json', 'w', encoding='utf-8') as f:
    json.dump(data, f, indent=2, ensure_ascii=False)

print("Keys in getPlotInfo:", list(data.keys()))
for k, v in data.items():
    if k not in ['coordinates', 'points', 'wkt', 'geojson']:
        print(f"  {k}: {repr(v)[:150]}")
    else:
        print(f"  {k}: (length {len(str(v))}) {repr(v)[:100]}")
