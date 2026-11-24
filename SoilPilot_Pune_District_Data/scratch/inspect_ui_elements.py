from bs4 import BeautifulSoup
with open('SoilPilot_Pune_District_Data/scratch/index.html', 'r', encoding='utf-8') as f:
    soup = BeautifulSoup(f.read(), 'html.parser')

print("=== ALL BUTTONS ===")
for b in soup.find_all('button'):
    print(f"ID: {b.get('id')}, class: {b.get('class')}, onclick: {b.get('onclick')}, text: {b.get_text(strip=True)}")

print("\n=== ALL LINKS (a href) ===")
for a in soup.find_all('a'):
    print(f"ID: {a.get('id')}, href: {a.get('href')}, onclick: {a.get('onclick')}, text: {a.get_text(strip=True)}")

print("\n=== ALL MODALS ===")
for m in soup.find_all('div', class_='modal'):
    print(f"Modal ID: {m.get('id')}")
