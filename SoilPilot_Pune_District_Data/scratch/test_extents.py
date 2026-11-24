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

# 1. Test getVVVVExtentGeoref
r_vvvv = s.post(f'{base_url}/rest/MapInfo/getVVVVExtentGeoref', data={
    'state': '27',
    'giscode': giscode,
    'srs': 'EPSG:4326'
}, verify=False)

print("getVVVVExtentGeoref status:", r_vvvv.status_code)
print("getVVVVExtentGeoref content:", r_vvvv.json())

# 2. Test getExtentGeoref for plot 1
# From earlier, plot 1 had plotid: 'XQ--SqQzS4GJp78zpmvloQ'
r_ext = s.post(f'{base_url}/rest/MapInfo/getExtentGeoref', data={
    'state': '27',
    'giscode': giscode,
    'plotid': 'XQ--SqQzS4GJp78zpmvloQ',
    'srs': 'EPSG:4326'
}, verify=False)

print("\ngetExtentGeoref status:", r_ext.status_code)
print("getExtentGeoref content:", r_ext.json())
