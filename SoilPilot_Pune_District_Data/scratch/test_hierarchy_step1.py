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

# Init session
s.get(f'{base_url}/27/index.html', verify=False)

def test_ep(name, path, data):
    print(f"\n==================== {name} ({path}) ====================")
    r = s.post(f'{base_url}/{path}', data=data, verify=False)
    print(f"Status: {r.status_code}, Content-Type: {r.headers.get('Content-Type')}")
    try:
        res = r.json()
        print(f"Type: {type(res)}, Length: {len(res) if hasattr(res, '__len__') else 'N/A'}")
        if isinstance(res, list):
            print("First 3 items:", res[:3])
        elif isinstance(res, dict):
            print("Keys:", list(res.keys())[:10])
            for k in list(res.keys())[:5]:
                print(f"  {k}: {repr(res[k])[:100]}")
        else:
            print("Value:", res)
        return res
    except Exception as e:
        print("Raw response (not json):", r.text[:300])
        return None

# 1. ActiveStateList
states = test_ep("ActiveStateList", "rest/Administration/ActiveStateList", {})

# 2. Levels count
cnt = test_ep("Levels Count", "rest/Levels/count", {'for': 'vsr', 'state': '27'})

# 3. Level labels
labels = test_ep("Level Labels", "rest/Levels/LevelLabels", {'state': '27'})

# 4. Level 0 -> Next levels (Category / District etc.)
lvl0 = test_ep("ListsAfterLevelGeoref Level 0", "rest/VillageMapService/ListsAfterLevelGeoref", {
    'state': '27',
    'level': '0',
    'codes': '',
    'hasmap': 'true'
})

# Let's see what Level 0 returned to understand how Category and District are selected!
