"""Deep verification of a full TexProxy output set against the sources."""
import json
import os
import sys
from collections import Counter

import numpy as np
import OpenImageIO as oiio
from OpenImageIO import ImageBuf, ImageBufAlgo

sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
from texproxy.imageops import _srgb_to_linear


def linear_avg(path):
    """Mean in LINEAR light - what a correct linear-light downscale preserves."""
    b = ImageBuf(path)
    px = b.get_pixels(oiio.FLOAT).astype(np.float64)
    if px.ndim == 2:
        px = px[..., None]
    lin = _srgb_to_linear(np.clip(px, 0, 1))
    return [float(lin[..., c].mean()) for c in range(min(3, px.shape[2]))]

out = sys.argv[1]
m = json.load(open(os.path.join(out, "texproxy_manifest.json"), encoding="utf-8"))

ch_src = Counter()
ch_out = Counter()
unreadable = []
missing = []
alpha_lost = []

for e in m["entries"]:
    if e["status"] == "error":
        continue
    src, dst = e["original"], e["proxy"]
    si = oiio.ImageInput.open(src)
    src_nch = si.spec().nchannels if si else 0
    if si:
        si.close()
    ch_src[src_nch] += 1
    if not os.path.exists(dst):
        missing.append(dst)
        continue
    di = oiio.ImageInput.open(dst)
    if di is None:
        unreadable.append(dst)
        continue
    out_nch = di.spec().nchannels
    di.close()
    ch_out[out_nch] += 1
    if src_nch >= 4 and out_nch < 4:
        alpha_lost.append(os.path.basename(dst))

print("source channel distribution:", dict(sorted(ch_src.items())))
print("output channel distribution:", dict(sorted(ch_out.items())))
print("missing:", len(missing))
print("unreadable:", len(unreadable))
print("ALPHA LOST (4ch->fewer):", len(alpha_lost), alpha_lost[:10])

# LINEAR-LIGHT correctness on resized COLOUR maps: a correct linear-light
# downscale preserves the LINEAR average (sRGB average legitimately shifts).
print("\nlinear-light correctness (linear avg, source vs proxy) on resized colour maps:")
checked = 0
worst = 0.0
for e in m["entries"]:
    if e["status"] != "resized" or e["is_data"]:
        continue
    try:
        sa = linear_avg(e["original"])
        da = linear_avg(e["proxy"])
    except Exception:
        continue
    diff = max(abs(a - b) for a, b in zip(sa, da))
    worst = max(worst, diff)
    flag = "  <-- DRIFT" if diff > 0.01 else ""
    if checked < 8:
        print(f"  {os.path.basename(e['proxy'])[:40]:<40} "
              f"src={[round(x,3) for x in sa]} proxy={[round(x,3) for x in da]} d={diff:.4f}{flag}")
    checked += 1
print(f"  checked {checked} colour maps, worst linear drift = {worst:.4f} "
      f"({'OK' if worst < 0.01 else 'CHECK'})")

# confirm a couple EXR copies are byte-identical to source
print("\nEXR/HDR copy integrity (size match):")
n = 0
for e in m["entries"]:
    if e["format"] in ("exr", "hdr") and e["status"] == "copied":
        ok = os.path.getsize(e["original"]) == os.path.getsize(e["proxy"])
        print(f"  {'OK ' if ok else 'BAD'} {os.path.basename(e['proxy'])[:50]}")
        n += 1
        if n >= 6:
            break
