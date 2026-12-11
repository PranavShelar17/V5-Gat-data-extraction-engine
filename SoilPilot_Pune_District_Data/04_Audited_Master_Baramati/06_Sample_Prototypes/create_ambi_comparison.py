from PIL import Image, ImageDraw, ImageFont

p1 = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_Current_IDW_crop.png"
p2 = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_optimal_calibrated_crop.png"

im1 = Image.open(p1)
im2 = Image.open(p2)

w, h = im1.size
# Create side by side
comb = Image.new('RGB', (w * 2 + 20, h + 60), color=(30, 30, 30))
comb.paste(im1, (0, 60))
comb.paste(im2, (w + 20, 60))

draw = ImageDraw.Draw(comb)
# Draw headers
draw.rectangle([(10, 10), (w - 10, 50)], fill=(180, 0, 0))
draw.text((20, 20), "BEFORE: Cuts across highway (South by ~38m)", fill=(255, 255, 255))

draw.rectangle([(w + 30, 10), (w * 2 + 10, 50)], fill=(0, 150, 0))
draw.text((w + 40, 20), "AFTER (CALIBRATED): Aligned to road bunds & field tracks", fill=(255, 255, 255))

out_comb = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_budruk_calibration_comparison.png"
comb.save(out_comb)
print("Saved side-by-side comparison artifact:", out_comb)
