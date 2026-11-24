import requests
import urllib3
urllib3.disable_warnings()

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://mahabhunakasha.mahabhumi.gov.in/27/index.html'
})
s.get('https://mahabhunakasha.mahabhumi.gov.in/27/index.html', verify=False)

base = 'https://mahabhunakasha.mahabhumi.gov.in'

# 1. Test WMS GetCapabilities
r_wms = s.get(f'{base}/WMS?SERVICE=WMS&REQUEST=GetCapabilities', verify=False)
print("WMS GetCapabilities status:", r_wms.status_code, "Length:", len(r_wms.text), "Preview:", r_wms.text[:200])

# 2. Test WFS GetCapabilities
r_wfs = s.get(f'{base}/WFS?SERVICE=WFS&REQUEST=GetCapabilities', verify=False)
print("WFS GetCapabilities status:", r_wfs.status_code, "Length:", len(r_wfs.text), "Preview:", r_wfs.text[:200])
