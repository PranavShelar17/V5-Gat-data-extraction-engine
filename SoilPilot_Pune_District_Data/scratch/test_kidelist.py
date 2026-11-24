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

base_url = 'https://mahabhunakasha.mahabhumi.gov.in'
s.get(f'{base_url}/27/index.html', verify=False)

giscode = 'RVM2513272500130317880000'

r = s.post(f'{base_url}/rest/VillageMapService/kidelistFromGisCodeMH', data={
    'state': '27',
    'logedLevels': giscode
}, verify=False)

print(f"Status: {r.status_code}, Content-Type: {r.headers.get('Content-Type')}")
plots = r.json()
print(f"Total plots in Malegaon Budruk: {len(plots)}")
print("First 20 plots:", plots[:20])
print("Last 10 plots:", plots[-10:])
