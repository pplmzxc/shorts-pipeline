"""목소리 없이 화면만 미리 보기: python3 tools/preview.py spec.json out.jpg  (문장 길이로 시간을 어림)"""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image
from econ_view import frames
spec = json.load(open(sys.argv[1]))
tl, t, pts = [], 0.0, []
for si, sc in enumerate(spec["scenes"]):
    for li, ln in enumerate(sc["lines"]):
        d = max(1.6, len(ln["say"].replace(" ", "")) / 7.2) + spec.get("gap", .2)
        tl.append((si, li, t, t + d))
        pts += ([0.0] if not pts else []) + [t + min(1.3, d * .5), t + d - .05]
        t += d
ims = [f.resize((324, 576)) for f in frames(spec, tl, t + .5, only=pts)]
cols = 7
sheet = Image.new("RGB", (cols * 332, -(-len(ims) // cols) * 584), "white")
for i, im in enumerate(ims):
    sheet.paste(im, (i % cols * 332, i // cols * 584))
sheet.save(sys.argv[2], quality=88)
print(round(t, 1), "s", len(ims))
