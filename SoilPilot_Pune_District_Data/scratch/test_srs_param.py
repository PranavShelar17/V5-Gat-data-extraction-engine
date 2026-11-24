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

for srs_val in ['4326', 'EPSG:4326', '32643', 'EPSG:32643', '3857', '']:
    r = s.post(url, data={
        'state': '27',
        'giscode': giscode,
        'plotno': '1',
        'srs': srs_val
    }, verify=False)
    data = r.json()
    geom = data.get('the_geom')
    xmin = data.get('xmin')
    ymin = data.get('ymin')
    print(f"srs={repr(srs_val)}: xmin={xmin}, ymin={ymin}, geom_prefix={geom[:40] if geom else None}")
