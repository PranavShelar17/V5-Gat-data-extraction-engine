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

url = 'https://mahabhunakasha.mahabhumi.gov.in/rest/MapInfo/getPlotInfo'
giscode = 'RVM2513272500130317880000'

# Test 1: Comma-separated plot numbers
r1 = s.post(url, data={'state': '27', 'giscode': giscode, 'plotno': '1,2', 'srs': '4326'}, verify=False)
print("plotno='1,2' status:", r1.status_code, "Length:", len(r1.text), "Preview:", r1.text[:200])

# Test 2: plotno='all' or ''
r2 = s.post(url, data={'state': '27', 'giscode': giscode, 'plotno': 'all', 'srs': '4326'}, verify=False)
print("plotno='all' status:", r2.status_code, "Length:", len(r2.text), "Preview:", r2.text[:200])

# Test 3: check if there's any other endpoint in MapInfo or VillageMapService for all plots
# Let's test getVillageInfo or getPlotsInfo
for ep in ['getPlotsInfo', 'getAllPlotInfo', 'getVillagePlots', 'getVillageGeom']:
    r = s.post(f'https://mahabhunakasha.mahabhumi.gov.in/rest/MapInfo/{ep}', data={'state': '27', 'giscode': giscode, 'srs': '4326'}, verify=False)
    print(f"MapInfo/{ep}:", r.status_code)
