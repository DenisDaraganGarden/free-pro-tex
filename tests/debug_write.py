import sys, os, tempfile
import numpy as np
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
import OpenImageIO as oiio
from OpenImageIO import ImageBuf, ImageBufAlgo, ImageSpec, ROI
from texproxy.imageops import _apply_gamma, process_image

def srgb_avg(path_or_buf):
    b = ImageBuf(path_or_buf) if isinstance(path_or_buf, str) else path_or_buf
    return [round(x, 4) for x in ImageBufAlgo.computePixelStats(b).avg]

src_path = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\AET_FIELD_Summer-07.jpg"
src = ImageBuf(src_path)
spec = src.spec()
nch, ai = spec.nchannels, spec.alpha_channel
W = H = 1024
roi = ROI(0, W, 0, H, 0, 1, 0, nch)

# build 'ours' float sRGB buffer (known-correct in memory)
px = _apply_gamma(src.get_pixels(oiio.FLOAT), nch, ai, to_linear=True)
work = ImageBuf(ImageSpec(spec.width, spec.height, nch, oiio.FLOAT))
work.set_pixels(ROI(0, spec.width, 0, spec.height, 0, 1, 0, nch), px)
r = ImageBufAlgo.resize(work, "lanczos3", roi=roi)
spx = _apply_gamma(r.get_pixels(oiio.FLOAT), nch, ai, to_linear=False)
ours = ImageBuf(ImageSpec(W, H, nch, oiio.FLOAT))
ours.set_pixels(roi, spx)
print("in-memory 'ours' sRGB-avg:", srgb_avg(ours))

tmp = tempfile.gettempdir()
# write A: plain, as uint8, no spec fiddling
a = os.path.join(tmp, "dbg_A.jpg")
ours.write(a, oiio.UINT8)
print("A plain write uint8       :", srgb_avg(a))

# write B: set format on specmod then write (like engine)
b = os.path.join(tmp, "dbg_B.jpg")
osp = ours.specmod(); osp.format = oiio.UINT8
ours.write(b, oiio.UINT8)
print("B specmod.format write    :", srgb_avg(b))

# write C: tag oiio:ColorSpace = srgb_rec709_scene then write (like engine)
c = os.path.join(tmp, "dbg_C.jpg")
osp2 = ours.specmod(); osp2.attribute("oiio:ColorSpace", "srgb_rec709_scene")
ours.write(c, oiio.UINT8)
print("C +colorspace tag write   :", srgb_avg(c))

# engine end-to-end
e = os.path.join(tmp, "dbg_engine.jpg")
process_image(src_path, e, W, H, is_data=False, filtername="lanczos3", jpeg_quality=90, png_compression=6)
print("engine process_image file :", srgb_avg(e))
