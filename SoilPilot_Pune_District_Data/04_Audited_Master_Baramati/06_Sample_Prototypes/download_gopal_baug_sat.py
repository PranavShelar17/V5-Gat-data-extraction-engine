import math
import io
import requests
from PIL import Image, ImageDraw
import sqlite3

# Area of user screenshot 3: Gopal Baug to Navsala Pavana Devasthan
# lon: 74.275 to 74.290, lat: 18.268 to 18.280
min_lon, min_lat = 74.274, 18.269
max_lon, max_lat = 74.288, 18.280

zoom = 18
n = 2.0 ** zoom
x_start = int((min_lon + 180.0) / 360.0 * n)
x_end = int((max_lon + 180.0) / 360.0 * n)
y_start = int((1.0 - math.asinh(math.tan(math.radians(max_lat))) / math.pi) / 2.0 * n)
y_end = int((1.0 - math.asinh(math.tan(math.radians(min_lat))) / math.pi) / 2.0 * n)

width = (x_end - x_start + 1) * 256
height = (y_end - y_start + 1) * 256

print(f"Downloading tiles for Gopal Baug southern area: {width}x{height} px...")
stitched = Image.new('RGB', (width, height))
headers = {'User-Agent': 'Mozilla/5.0'}
for x in range(x_start, x_end + 1):
    for y in range(y_start, y_end + 1):
        url = f"https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={zoom}"
        try:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                t = Image.open(io.BytesIO(r.content))
                stitched.paste(t, ((x - x_start) * 256, (y - y_start) * 256))
        except Exception as e:
            pass

out_sat = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\gopal_baug_sat.png"
stitched.save(out_sat)
print("Saved satellite patch:", out_sat)
