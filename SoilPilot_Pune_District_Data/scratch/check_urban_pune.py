import requests
import json
import urllib3
urllib3.disable_warnings()

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://mahabhunakasha.mahabhumi.gov.in/27/index.html'
})
base_url = 'https://mahabhunakasha.mahabhumi.gov.in'
s.get(f'{base_url}/27/index.html', verify=False)

r_u = s.post(f'{base_url}/rest/VillageMapService/ListsAfterLevelGeoref', data={
    'state': '27',
    'level': '2',
    'codes': 'U,25,',
    'hasmap': 'true'
}, verify=False).json()

print("Urban Pune response:", r_u)
