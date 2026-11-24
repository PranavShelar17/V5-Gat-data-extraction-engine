import requests
import urllib3
urllib3.disable_warnings()

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://mahabhunakasha.mahabhumi.gov.in/27/index.html'
})
s.get('https://mahabhunakasha.mahabhumi.gov.in/27/index.html', verify=False)

url = 'https://mahabhunakasha.mahabhumi.gov.in/27/signplotreport.jsp?state=27&giscode=RVM2513272500130317880000&plotno=1'
r = s.get(url, verify=False)
print("signplotreport.jsp status:", r.status_code)
print("Content-Type:", r.headers.get('Content-Type'))
print("Content length:", len(r.text))
print("Preview:", r.text[:500])
