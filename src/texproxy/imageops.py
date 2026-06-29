"""Low-level image operations built on OpenImageIO.

All resizing preserves the properties that matter for a 3ds Max / Corona
pipeline: pixel datatype (uint8/uint16/half/float), channel count + names,
alpha, and EXR/TIFF compression. Colour maps are downscaled in linear light;
linear *data* maps (normal/roughness/displacement/...) are resized directly.
"""
from __future__ import annotations

import os
import re

import numpy as np
import OpenImageIO as oiio
from OpenImageIO import ImageBuf, ImageBufAlgo, ImageSpec, ROI

from .settings import FLOAT_EXTS, DATA_WORDS, DATA_SHORT_TOKENS

_TOKEN_SPLIT = re.compile(r"[ _\-.()]+")


def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, None)  # resize overshoot can dip below 0; clamp before power
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def _apply_gamma(px: np.ndarray, nch: int, alpha_idx: int, to_linear: bool) -> np.ndarray:
    """Apply sRGB<->linear to colour channels only (alpha left untouched).

    `px` is a float array from OIIO get_pixels (values 0..1). Returns a
    contiguous float32 array ready for set_pixels.
    """
    arr = px.astype(np.float32, copy=True)
    if arr.ndim == 2:                       # (H,W) single channel -> (H,W,1)
        arr = arr[..., None]
    color_idx = [i for i in range(arr.shape[2]) if i != alpha_idx]
    if color_idx:
        sub = arr[..., color_idx]
        if to_linear:
            sub = _srgb_to_linear(sub)
        else:
            sub = np.clip(_linear_to_srgb(sub), 0.0, 1.0)
        arr[..., color_idx] = sub.astype(np.float32)
    return np.ascontiguousarray(arr)


class ImageInfo:
    __slots__ = ("width", "height", "nchannels", "fmt", "colorspace", "ext", "ok", "error")

    def __init__(self, width=0, height=0, nchannels=0, fmt="", colorspace="",
                 ext="", ok=False, error=""):
        self.width = width
        self.height = height
        self.nchannels = nchannels
        self.fmt = fmt
        self.colorspace = colorspace
        self.ext = ext
        self.ok = ok
        self.error = error

    @property
    def long_edge(self) -> int:
        return max(self.width, self.height)


def read_info(path: str) -> ImageInfo:
    """Header-only read (fast, no pixel decode) to get dimensions/format."""
    ext = os.path.splitext(path)[1].lower()
    inp = oiio.ImageInput.open(path)
    if inp is None:
        return ImageInfo(ext=ext, ok=False, error=oiio.geterror() or "cannot open")
    try:
        s = inp.spec()
        return ImageInfo(
            width=s.width, height=s.height, nchannels=s.nchannels,
            fmt=str(s.format),
            colorspace=s.get_string_attribute("oiio:ColorSpace") or "",
            ext=ext, ok=True,
        )
    finally:
        inp.close()


def is_data_map(path: str, colorspace: str) -> bool:
    """True if the image is linear *data* (resize directly, no sRGB transform).

    Priority matters:
      1. EXR/HDR are always linear data.
      2. A data-map filename suffix (_normal/_disp/_rough/...) WINS over the
         colorspace tag. 8-bit JPEG/PNG carry no real colorspace metadata, so
         OIIO just *assumes* sRGB - that assumption must not corrupt a normal map.
      3. Otherwise trust an explicit colorspace tag.
      4. Default: treat as sRGB colour.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in FLOAT_EXTS:
        return True
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    # long unambiguous words anywhere in the name
    if any(w in stem for w in DATA_WORDS):
        return True
    # short channel suffix as the trailing token (e.g. wood_n, wall_g)
    tokens = [t for t in _TOKEN_SPLIT.split(stem) if t]
    if tokens and tokens[-1] in DATA_SHORT_TOKENS:
        return True
    cs = (colorspace or "").lower()
    if cs:
        if any(k in cs for k in ("srgb", "gamma")):
            return False
        if any(k in cs for k in ("lin", "raw", "data", "scene-linear")):
            return True
    return False


def _nearest_pow2(n: int) -> int:
    if n < 1:
        return 1
    lower = 1 << (n.bit_length() - 1)
    upper = lower << 1
    return lower if (n - lower) < (upper - n) else upper


def compute_target(w: int, h: int, *, mode: str, max_edge: int,
                   percentage: float, min_size: int, force_pow2: bool):
    """Return (new_w, new_h) honouring downscale-only + min size + pow2."""
    if mode == "percentage":
        scale = percentage / 100.0
    else:
        long_edge = max(w, h)
        scale = min(1.0, max_edge / long_edge)

    nw = max(1, round(w * scale))
    nh = max(1, round(h * scale))

    if force_pow2:
        nw, nh = _nearest_pow2(nw), _nearest_pow2(nh)

    # never upscale
    nw, nh = min(nw, w), min(nh, h)

    # respect a minimum long edge (don't shrink to nothing)
    long_new = max(nw, nh)
    if long_new < min_size and max(w, h) >= min_size:
        boost = min_size / long_new
        nw = min(w, max(1, round(nw * boost)))
        nh = min(h, max(1, round(nh * boost)))
    return nw, nh


def _set_encoding(spec, ext: str, jpeg_quality: int, png_compression: int,
                  src_compression: str):
    if ext in (".jpg", ".jpeg", ".jpe", ".jfif"):
        spec.attribute("CompressionQuality", int(jpeg_quality))
        spec.attribute("Compression", "jpeg")
    elif ext == ".png":
        spec.attribute("png:compressionLevel", int(png_compression))
    elif src_compression and src_compression not in ("none", ""):
        # preserve original EXR/TIFF compression (piz/zip/lzw/...)
        spec.attribute("compression", src_compression)


def process_image(src_path: str, dst_path: str, new_w: int, new_h: int, *,
                  is_data: bool, filtername: str, jpeg_quality: int,
                  png_compression: int) -> tuple[int, int]:
    """Resize src -> dst at (new_w,new_h), preserving datatype/channels/alpha.

    Returns (out_w, out_h). Raises RuntimeError on failure.
    """
    src = ImageBuf(src_path)
    if src.has_error:
        raise RuntimeError(f"read failed: {src.geterror()}")

    spec = src.spec()
    src_fmt = spec.format
    nch = spec.nchannels
    alpha_idx = spec.alpha_channel  # -1 if no alpha
    ext = os.path.splitext(dst_path)[1].lower()
    src_compression = spec.get_string_attribute("compression") or ""

    # Colour maps are downscaled in LINEAR light so they don't darken. We do the
    # sRGB<->linear transform ourselves with numpy (exact, deterministic) instead
    # of OIIO colorconvert, which depends on a colour config that is not reliably
    # present in a frozen/standalone build or on a colleague's machine.
    if is_data:
        work = src
    else:
        px = _apply_gamma(src.get_pixels(oiio.FLOAT), nch, alpha_idx, to_linear=True)
        work = ImageBuf(ImageSpec(spec.width, spec.height, nch, oiio.FLOAT))
        work.set_pixels(ROI(0, spec.width, 0, spec.height, 0, 1, 0, nch), px)

    roi = ROI(0, new_w, 0, new_h, 0, 1, 0, nch)
    res = ImageBufAlgo.resize(work, filtername, roi=roi)
    if res.has_error:
        raise RuntimeError(f"resize failed: {res.geterror()}")

    if not is_data:
        px = _apply_gamma(res.get_pixels(oiio.FLOAT), nch, alpha_idx, to_linear=False)
        res = ImageBuf(ImageSpec(new_w, new_h, nch, oiio.FLOAT))
        res.set_pixels(ROI(0, new_w, 0, new_h, 0, 1, 0, nch), px)

    # NB: do NOT set out_spec.format here - reassigning .format on a buffer that
    # already holds float storage reinterprets the bytes and corrupts the image.
    # The output datatype is handled correctly by write(dst_path, src_fmt) below.
    out_spec = res.specmod()
    cs = spec.get_string_attribute("oiio:ColorSpace")
    if cs:
        out_spec.attribute("oiio:ColorSpace", cs)
    _set_encoding(out_spec, ext, jpeg_quality, png_compression, src_compression)

    os.makedirs(os.path.dirname(dst_path) or ".", exist_ok=True)
    if not res.write(dst_path, src_fmt):
        raise RuntimeError(f"write failed: {res.geterror()}")

    return new_w, new_h
