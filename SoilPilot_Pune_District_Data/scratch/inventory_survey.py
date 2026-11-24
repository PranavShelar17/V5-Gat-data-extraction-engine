import requests
import json
import time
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

# Fetch talukas of Pune (District 25)
r_talukas = s.post(f'{base_url}/rest/VillageMapService/ListsAfterLevelGeoref', data={
    'state': '27',
    'level': '2',
    'codes': 'R,25,',
    'hasmap': 'true'
}, verify=False).json()

talukas = r_talukas[0]
print(f"Total Talukas found for Pune (Rural): {len(talukas)}")

total_villages = 0
taluka_stats = []

for t in talukas:
    t_code = t['code']
    t_name = t['value']
    # Fetch villages
    r_v = s.post(f'{base_url}/rest/VillageMapService/ListsAfterLevelGeoref', data={
        'state': '27',
        'level': '3',
        'codes': f'R,25,{t_code},',
        'hasmap': 'true'
    }, verify=False).json()
    v_list = r_v[0] if r_v else []
    total_villages += len(v_list)
    taluka_stats.append({
        'taluka_code': t_code,
        'taluka_name': t_name,
        'village_count': len(v_list)
    })
    print(f"Taluka {t_code} ({t_name}): {len(v_list)} villages")
    time.sleep(0.3)

print(f"\nTOTAL VILLAGES ACROSS ALL PUNE TALUKAS: {total_villages}")
