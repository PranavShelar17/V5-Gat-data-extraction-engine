from PIL import Image

p = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_overlay.png"
im = Image.open(p)
w, h = im.size

# Let's crop 4 quadrants or central portion
crop_center = im.crop((int(w * 0.15), int(h * 0.2), int(w * 0.85), int(h * 0.8)))
crop_center.save(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_crop_center.png")
print("Saved crop_center")
