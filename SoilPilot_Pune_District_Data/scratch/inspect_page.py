import requests
import re
from bs4 import BeautifulSoup
import urllib3
urllib3.disable_warnings()

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
})

r = s.get('https://mahabhunakasha.mahabhumi.gov.in/27/index.html', verify=False)
soup = BeautifulSoup(r.text, 'html.parser')

with open('SoilPilot_Pune_District_Data/scratch/index.html', 'w', encoding='utf-8') as f:
    f.write(r.text)

print(f"Downloaded index.html: {len(r.text)} bytes")

scripts = soup.find_all('script')
print(f"Total script tags: {len(scripts)}")

for i, sc in enumerate(scripts):
    src = sc.get('src')
    if src:
        print(f"Script {i} src: {src}")
    else:
        txt = sc.string or sc.text or ''
        print(f"Script {i} inline, length {len(txt)}")
        # search for ajax or fetch or endpoints
        endpoints = re.findall(r'(?:url\s*:\s*|href\s*=\s*|fetch\s*\(\s*|get\s*\(\s*|post\s*\(\s*)[\'"`]([^\'"`]+)[\'"`]', txt, re.IGNORECASE)
        print(f"  Endpoints found in script {i}: {endpoints}")

# Also look for UI elements: selects, inputs, forms
selects = soup.find_all('select')
print(f"\nSelect elements ({len(selects)}):")
for sel in selects:
    print(f"  id: {sel.get('id')}, name: {sel.get('name')}, class: {sel.get('class')}")
