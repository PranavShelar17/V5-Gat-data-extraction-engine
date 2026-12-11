from PIL import Image, ImageDraw

p_user = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795504881928_8d5c5c7f.jpg"
p_after = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\gopal_baug_calibrated_crop.png"

im_u = Image.open(p_user)
im_a = Image.open(p_after)

# Resize to match height
target_h = 500
im_u_resized = im_u.resize((int(im_u.width * target_h / im_u.height), target_h), Image.Resampling.LANCZOS)
im_a_resized = im_a.resize((int(im_a.width * target_h / im_a.height), target_h), Image.Resampling.LANCZOS)

total_w = im_u_resized.width + im_a_resized.width + 20
comb = Image.new('RGB', (total_w, target_h + 60), color=(25, 25, 25))
comb.paste(im_u_resized, (0, 60))
comb.paste(im_a_resized, (im_u_resized.width + 20, 60))

draw = ImageDraw.Draw(comb)
# Labels
draw.rectangle([(10, 10), (im_u_resized.width - 10, 50)], fill=(180, 0, 0))
draw.text((20, 20), "BEFORE (Your Screenshot): Over-shifted North by ~65m", fill=(255, 255, 255))

draw.rectangle([(im_u_resized.width + 30, 10), (total_w - 10, 50)], fill=(0, 150, 0))
draw.text((im_u_resized.width + 40, 20), "AFTER (3-Point Ground Triangulation): Snapped to Stream & Bunds", fill=(255, 255, 255))

out_comb = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\gopal_baug_comparison.png"
comb.save(out_comb)
print("Saved comparison:", out_comb)
