import sys
import numpy as np
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
import OpenImageIO as oiio
from OpenImageIO import ImageBuf, ImageBufAlgo, ImageSpec, ROI
from texproxy.imageops import _apply_gamma

def avg(buf):
    s = ImageBufAlgo.computePixelStats(buf)
    return [round(x, 4) for x in s.avg]

p = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\AET_FIELD_Summer-07.jpg"
src = ImageBuf(p)
spec = src.spec()
nch, ai = spec.nchannels, spec.alpha_channel
print("src avg (uint8 sRGB):", avg(src))

px = src.get_pixels(oiio.FLOAT)

# passthrough via set_pixels
b1 = ImageBuf(ImageSpec(spec.width, spec.height, nch, oiio.FLOAT))
b1.set_pixels(ROI(0, spec.width, 0, spec.height, 0, 1, 0, nch), px)
print("passthrough set_pixels avg:", avg(b1), "(should match src)")

# linear buffer
lin = _apply_gamma(px, nch, ai, to_linear=True)
work = ImageBuf(ImageSpec(spec.width, spec.height, nch, oiio.FLOAT))
work.set_pixels(ROI(0, spec.width, 0, spec.height, 0, 1, 0, nch), lin)
print("linear buffer avg:", avg(work))

# resize linear
res = ImageBufAlgo.resize(work, "lanczos3", roi=ROI(0,1024,0,1024,0,1,0,nch))
print("resized linear avg:", avg(res))

# back to srgb
spx = _apply_gamma(res.get_pixels(oiio.FLOAT), nch, ai, to_linear=False)
out = ImageBuf(ImageSpec(1024,1024,nch,oiio.FLOAT))
out.set_pixels(ROI(0,1024,0,1024,0,1,0,nch), spx)
print("final sRGB avg:", avg(out), "(should match src avg)")
