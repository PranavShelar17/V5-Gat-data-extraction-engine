with open('SoilPilot_Pune_District_Data/scratch/index.html', 'r', encoding='utf-8') as f:
    html = f.read()

from bs4 import BeautifulSoup
soup = BeautifulSoup(html, 'html.parser')

scripts = soup.find_all('script')
print("=== SCRIPT 9 CONTENT ===")
print(scripts[9].text)

print("\n=== SIDEBAR / MENU / FORM ELEMENTS ===")
for div in soup.find_all(['div', 'nav', 'ul'], class_=lambda c: c and any(k in str(c).lower() for k in ['sidebar', 'menu', 'panel', 'nav', 'tab', 'tree'])):
    print(f"Tag: {div.name}, ID: {div.get('id')}, Class: {div.get('class')}")
