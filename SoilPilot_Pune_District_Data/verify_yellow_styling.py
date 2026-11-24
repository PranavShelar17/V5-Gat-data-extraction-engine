import os

base = r'Pune_District_Gat_Data/Baramati'
villages = ['Ambi_Budruk', 'Malegaon_Budruk', 'Morgaon', 'Karhati', 'Kutwalwadi']

print("=== VERIFYING YELLOW BOUNDARY STYLING (MATCHING PHOTO 2) ===")
for v in villages:
    p = os.path.join(base, v, 'Gat_Boundaries.kml')
    if os.path.exists(p):
        with open(p, 'r', encoding='utf-8') as f:
            txt = f.read()
        has_style = '<Style id="yellowBoundary">' in txt
        has_color = 'ff00ffff' in txt
        has_zero_fill = '<fill>0</fill>' in txt
        has_outline = '<outline>1</outline>' in txt
        style_urls = txt.count('<styleUrl>#yellowBoundary</styleUrl>')
        extrudes = txt.count('<extrude>1</extrude>')
        print(f"Village: {v:<18} | Style: {has_style} | Fill=0: {has_zero_fill} | Outline=1: {has_outline} | Yellow Color: {has_color} | Placemarks Styled: {style_urls} | Extrude=1: {extrudes}")
    else:
        print(f"Village: {v:<18} | File Not Found: {p}")
