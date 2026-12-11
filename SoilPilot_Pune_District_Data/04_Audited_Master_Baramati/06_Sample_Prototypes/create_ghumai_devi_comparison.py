from PIL import Image, ImageDraw

p1 = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_crop_center.png"
p2 = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_gradient_crop.png"

im1 = Image.open(p1)
im2 = Image.open(p2)

w, h = im1.size
comb = Image.new('RGB', (w * 2 + 20, h + 60), color=(30, 30, 30))
comb.paste(im1, (0, 60))
comb.paste(im2, (w + 20, 60))

draw = ImageDraw.Draw(comb)
draw.rectangle([(10, 10), (w - 10, 50)], fill=(180, 0, 0))
draw.text((20, 20), "BEFORE: Flat shift creates ~60m error at Ghumai Devi (North)", fill=(255, 255, 255))

draw.rectangle([(w + 30, 10), (w * 2 + 10, 50)], fill=(0, 150, 0))
draw.text((w + 40, 20), "AFTER: 2-Point Stretch Model snaps to road corridor & bunds", fill=(255, 255, 255))

out_p = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_calibration_comparison.png"
comb.save(out_p)
print("Saved comparison artifact:", out_p)
