import json, os, sys
import numpy as np
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
import OpenImageIO as oiio
from OpenImageIO import ImageBuf
from texproxy.imageops import _srgb_to_linear

def linear_avg(path):
    b = ImageBuf(path)
    px = b.get_pixels(oiio.FLOAT).astype(np.float64)
    if px.ndim == 2: px = px[..., None]
    lin = _srgb_to_linear(np.clip(px, 0, 1))
    return [float(lin[..., c].mean()) for c in range(min(3, px.shape[2]))]

out = sys.argv[1]
m = json.load(open(os.path.join(out, "texproxy_manifest.json"), encoding="utf-8"))
rows = []
for e in m["entries"]:
    if e["status"] != "resized" or e["is_data"]:
        continue
    try:
        sa, da = linear_avg(e["original"]), linear_avg(e["proxy"])
        d = max(abs(a-b) for a,b in zip(sa,da))
        rows.append((d, e["format"], e["orig_w"], e["orig_h"], os.path.basename(e["original"])))
    except Exception:
        pass
rows.sort(reverse=True)
print("TOP 8 worst linear-light drift:")
for d, fmt, w, h, name in rows[:8]:
    print(f"  d={d:.4f}  {fmt:<4} {w}x{h}  {name[:50]}")
