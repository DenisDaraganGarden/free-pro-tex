import sys
import numpy as np
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
import OpenImageIO as oiio
from OpenImageIO import ImageBuf, ImageBufAlgo, ImageSpec, ROI
from texproxy.imageops import _apply_gamma, _srgb_to_linear

def srgb_avg(buf):
    return [round(x, 4) for x in ImageBufAlgo.computePixelStats(buf).avg]

def linear_avg(buf):
    """Average in LINEAR light - the quantity a correct downscale must preserve."""
    px = buf.get_pixels(oiio.FLOAT).astype(np.float64)
    if px.ndim == 2: px = px[..., None]
    lin = _srgb_to_linear(np.clip(px, 0, 1))
    return [round(float(lin[..., c].mean()), 4) for c in range(min(3, px.shape[2]))]

p = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\AET_FIELD_Summer-07.jpg"
src = ImageBuf(p)
spec = src.spec()
nch, ai = spec.nchannels, spec.alpha_channel
W = H = 1024
roi = ROI(0, W, 0, H, 0, 1, 0, nch)
print("SRC          sRGB-avg", srgb_avg(src), " linear-avg", linear_avg(src))

# 1) naive: resize directly in sRGB (the slightly-wrong, common method)
naive = ImageBufAlgo.resize(src, "lanczos3", roi=roi)
print("naive sRGB   sRGB-avg", srgb_avg(naive), " linear-avg", linear_avg(naive))

# 2) numpy linear-light (our engine)
px = _apply_gamma(src.get_pixels(oiio.FLOAT), nch, ai, to_linear=True)
work = ImageBuf(ImageSpec(spec.width, spec.height, nch, oiio.FLOAT))
work.set_pixels(ROI(0, spec.width, 0, spec.height, 0, 1, 0, nch), px)
r2 = ImageBufAlgo.resize(work, "lanczos3", roi=roi)
spx = _apply_gamma(r2.get_pixels(oiio.FLOAT), nch, ai, to_linear=False)
ours = ImageBuf(ImageSpec(W, H, nch, oiio.FLOAT))
ours.set_pixels(roi, spx)
print("numpy linear sRGB-avg", srgb_avg(ours), " linear-avg", linear_avg(ours))

# 3) OIIO colorconvert linear-light (ground truth where the colour config works)
lin = ImageBufAlgo.colorconvert(src, "sRGB", "linear")
print("  colorconvert ok? has_error =", lin.has_error, lin.geterror() if lin.has_error else "")
r3 = ImageBufAlgo.resize(lin, "lanczos3", roi=roi)
oiioback = ImageBufAlgo.colorconvert(r3, "linear", "sRGB")
print("OIIO  linear sRGB-avg", srgb_avg(oiioback), " linear-avg", linear_avg(oiioback))
