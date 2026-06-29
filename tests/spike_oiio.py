"""
Tech-spike: verify OpenImageIO can downscale every critical texture format
while preserving the properties that matter for 3ds Max / Corona:
  - EXR  -> stays float/half, same channels, same compression  (displacement!)
  - HDR  -> stays float
  - PNG  -> keeps alpha and bit depth
  - TIFF -> keeps bit depth / compression
  - JPG  -> sRGB-correct (linear-light) downscale

Run:  .venv\Scripts\python.exe tests\spike_oiio.py
"""
import os
import sys
import time

import OpenImageIO as oiio
from OpenImageIO import ImageBuf, ImageBufAlgo, ImageSpec, ROI, TypeDesc

OUT = os.path.join(os.environ.get("TEMP", "."), "texproxy_spike_out")
os.makedirs(OUT, exist_ok=True)

SAMPLES = {
    "EXR_8K_displacement": r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\tiwibaefw_8K_Displacement.exr",
    "HDR_8K_sky":          r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\3DCollective_HDRi_075_1210_8K.hdr",
    "JPG_color":           r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\AET_FIELD_Summer-07.jpg",
    "PNG_big":             r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\ChatGPT Image 20 апр. 2026 г., 04_38_27.png",
    "TIFF":                r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT\1dbb5ac148ce.tif",
}

TARGET_LONG_EDGE = 2048
# data/linear formats must NOT get an sRGB transform
DATA_EXT = {".exr", ".hdr"}


def describe(buf):
    s = buf.spec()
    return {
        "w": s.width, "h": s.height, "nch": s.nchannels,
        "fmt": str(s.format),
        "chans": ",".join(s.channelnames),
        "compression": s.get_string_attribute("compression") or "(none)",
        "oiio:ColorSpace": s.get_string_attribute("oiio:ColorSpace") or "(unset)",
    }


def mb(path):
    return round(os.path.getsize(path) / (1024 * 1024), 2)


def process(label, path):
    print("=" * 70)
    print(f"[{label}]  {os.path.basename(path)}")
    if not os.path.exists(path):
        print("  !! FILE NOT FOUND -- skipping")
        return False
    ext = os.path.splitext(path)[1].lower()
    t0 = time.time()

    src = ImageBuf(path)
    if src.has_error:
        print("  !! READ ERROR:", src.geterror())
        return False
    si = describe(src)
    print(f"  IN : {si['w']}x{si['h']} {si['nch']}ch {si['fmt']} "
          f"comp={si['compression']} cs={si['oiio:ColorSpace']} chans=[{si['chans']}]  {mb(path)} MB")

    # compute new size (only downscale, keep aspect)
    long_edge = max(si["w"], si["h"])
    if long_edge <= TARGET_LONG_EDGE:
        print("  -> already small, would copy as-is")
        return True
    scale = TARGET_LONG_EDGE / long_edge
    nw, nh = max(1, round(si["w"] * scale)), max(1, round(si["h"] * scale))

    is_data = ext in DATA_EXT
    work = src
    # sRGB color maps: downscale in linear light to avoid darkening
    if not is_data:
        lin = ImageBufAlgo.colorconvert(src, "sRGB", "linear")
        if lin.has_error:
            print("  (colorconvert sRGB->linear unavailable, resizing in native space):", lin.geterror())
        else:
            work = lin

    # filter: no-overshoot for data (avoid displacement spikes), sharp lanczos for color
    filtername = "cubic" if is_data else "lanczos3"
    roi = ROI(0, nw, 0, nh, 0, 1, 0, si["nch"])
    res = ImageBufAlgo.resize(work, filtername, roi=roi)
    if res.has_error:
        print("  !! RESIZE ERROR:", res.geterror())
        return False

    if not is_data and work is not src:
        back = ImageBufAlgo.colorconvert(res, "linear", "sRGB")
        if not back.has_error:
            res = back

    # preserve original pixel datatype + compression on write
    out_path = os.path.join(OUT, f"{label}{ext}")
    res.specmod().format = src.spec().format
    if si["compression"] != "(none)":
        res.specmod().attribute("compression", si["compression"])
    ok = res.write(out_path, src.spec().format)
    if not ok:
        print("  !! WRITE ERROR:", res.geterror())
        return False

    # re-read to confirm preserved properties
    chk = ImageBuf(out_path)
    co = describe(chk)
    print(f"  OUT: {co['w']}x{co['h']} {co['nch']}ch {co['fmt']} "
          f"comp={co['compression']} chans=[{co['chans']}]  {mb(out_path)} MB  "
          f"({time.time()-t0:.1f}s)")

    # assertions
    fmt_ok = co["fmt"] == si["fmt"]
    ch_ok = co["nch"] == si["nch"]
    size_ok = max(co["w"], co["h"]) == TARGET_LONG_EDGE
    verdict = "PASS" if (fmt_ok and ch_ok and size_ok) else "FAIL"
    if not fmt_ok:
        print(f"  !! datatype changed {si['fmt']} -> {co['fmt']}")
    if not ch_ok:
        print(f"  !! channel count changed {si['nch']} -> {co['nch']}")
    print(f"  VERDICT: {verdict}")
    return verdict == "PASS"


def main():
    print("OIIO", oiio.__version__, "| out:", OUT)
    results = {}
    for label, path in SAMPLES.items():
        try:
            results[label] = process(label, path)
        except Exception as e:
            print("  !! EXCEPTION:", repr(e))
            results[label] = False
    print("=" * 70)
    print("SUMMARY:")
    for k, v in results.items():
        print(f"  {'PASS' if v else 'FAIL'}  {k}")
    sys.exit(0 if all(results.values()) else 1)


if __name__ == "__main__":
    main()
