import re

user_kml_path = r'SoilPilot_Pune_District_Data/scratch/user_aligned_mmkh/doc.kml'
with open(user_kml_path, 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

yellow_style = """    <Style id="yellowBoundary">
      <LineStyle>
        <color>ff00ffff</color>
        <width>2.5</width>
      </LineStyle>
      <PolyStyle>
        <fill>0</fill>
        <outline>1</outline>
      </PolyStyle>
      <LabelStyle>
        <scale>0</scale>
      </LabelStyle>
    </Style>"""

text = re.sub(r'<Style id="PolyStyle00">.*?</Style>', yellow_style, text, flags=re.DOTALL)
text = text.replace('#PolyStyle00', '#yellowBoundary')

out_path = r'SoilPilot_Pune_District_Data/scratch/Malegaon_Khurd_User_Perfect_Yellow.kml'
with open(out_path, 'w', encoding='utf-8') as f:
    f.write(text)

print("Restyled User Perfect Malegaon Khurd saved to:", out_path)
