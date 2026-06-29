import sys
import numpy as np
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
import OpenImageIO as oiio
from OpenImageIO import ImageBuf, ImageBufAlgo, ImageSpec, ROI
from texproxy.imageops import _srgb_to_linear, _linear_to_srgb, _apply_gamma

p = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\AET_FIELD_Summer-07.jpg"
src = ImageBuf(p)
spec = src.spec()
nch, ai = spec.nchannels, spec.alpha_channel
print("src:", spec.width, spec.height, nch, "alpha_idx", ai, "fmt", str(spec.format))

px = src.get_pixels(oiio.FLOAT)
print("get_pixels shape", px.shape, "dtype", px.dtype, "avg", px.mean(axis=(0,1)))

# stage 1: pure get/set passthrough (no gamma, no resize)
b1 = ImageBuf(ImageSpec(spec.width, spec.height, nch, oiio.FLOAT))
b1.set_pixels(ROI(0, spec.width, 0, spec.height, 0, 1, 0, nch), px)
print("after set_pixels avg", b1.get_pixels(oiio.FLOAT).mean(axis=(0,1)))

# stage 2: gamma round trip no resize
lin = _apply_gamma(px, nch, ai, to_linear=True)
print("linear avg", lin.mean(axis=(0,1)))
back = _apply_gamma(lin, nch, ai, to_linear=False)
print("back-to-srgb avg", back.mean(axis=(0,1)), "(should match get_pixels avg)")

# stage 3: full path with resize to 1024
work = ImageBuf(ImageSpec(spec.width, spec.height, nch, oiio.FLOAT))
work.set_pixels(ROI(0, spec.width, 0, spec.height, 0, 1, 0, nch), lin)
res = ImageBufAlgo.resize(work, "lanczos3", roi=ROI(0,1024,0,1024,0,1,0,nch))
rpx = res.get_pixels(oiio.FLOAT)
print("resized linear avg", rpx.mean(axis=(0,1)))
spx = _apply_gamma(rpx, nch, ai, to_linear=False)
print("resized back-to-srgb avg", spx.mean(axis=(0,1)))
