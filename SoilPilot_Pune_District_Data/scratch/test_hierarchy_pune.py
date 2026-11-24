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

def get_levels(level, codes):
    r = s.post(f'{base_url}/rest/VillageMapService/ListsAfterLevelGeoref', data={
        'state': '27',
        'level': str(level),
        'codes': codes,
        'hasmap': 'true'
    }, verify=False)
    return r.json()

# 1. Level 1 with codes 'R,' (Category: Rural)
res_l1 = get_levels(1, 'R,')
print(f"Level 1 (codes='R,') returned {len(res_l1)} lists")
districts = res_l1[0]
print(f"Districts count: {len(districts)}")
pune_d = [d for d in districts if d['code'] == '25' or 'पुणे' in d['value']]
print("Pune District:", pune_d)

# 2. Level 2 with codes 'R,25,' (Category: Rural, District: 25 Pune)
res_l2 = get_levels(2, 'R,25,')
print(f"\nLevel 2 (codes='R,25,') returned {len(res_l2)} lists")
talukas = res_l2[0]
print(f"Talukas count in Pune: {len(talukas)}")
for t in talukas:
    print(f"  Taluka Code: {t['code']}, Value: {t['value']}, hasData: {t.get('extraParms', {}).get('hasData')}")

# 3. Level 3 with codes 'R,25,13,' (Baramati Taluka)
res_l3 = get_levels(3, 'R,25,13,')
print(f"\nLevel 3 (codes='R,25,13,') returned {len(res_l3)} lists")
villages = res_l3[0]
print(f"Villages count in Baramati: {len(villages)}")
malegaon = [v for v in villages if 'माळेगांव' in v['value'] or '272500130317880000' in str(v.get('code'))]
print("Malegaon village entries:", malegaon)
print("Sample first 3 villages:")
for v in villages[:3]:
    print(" ", v)
