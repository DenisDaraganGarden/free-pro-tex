"""User-facing settings for a TexProxy run (serializable to/from the manifest)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict

# Texture extensions we recognise as input.
SUPPORTED_EXTS = {
    ".jpg", ".jpeg", ".jpe", ".jfif",
    ".png", ".tif", ".tiff", ".tga", ".bmp", ".webp", ".psd",
    ".exr", ".hdr",
}

# Float / HDR / linear-data formats handled by the dedicated "float" rules.
FLOAT_EXTS = {".exr", ".hdr"}

# Long, unambiguous data-map words. Matched as a SUBSTRING of the filename stem.
# ONLY words long enough that they don't appear inside unrelated words. (Short or
# risky ones like ior/orm/mask/disp/spec live in DATA_SHORT_TOKENS instead, e.g.
# "ior" must not flag "interior", "mask" must not flag "damask".)
DATA_WORDS = (
    "normal", "displacement", "roughness", "glossiness", "specular",
    "metalness", "metallic", "ambientocclusion", "translucency",
    "reflection", "opacity", "cavity", "vraydisp", "vraynormal",
)

# Short channel suffixes (archviz convention, e.g. wood_n / wall_g / tile_h).
# Matched ONLY as the LAST token of the stem so they never hit substrings.
# Colour channels (d/diff/diffuse/col/color/albedo/base/basecolor) are NOT here,
# so they correctly stay colour.
DATA_SHORT_TOKENS = frozenset((
    "n", "nor", "norm", "nrm", "normal",        # normal
    "b", "bmp", "bump",                          # bump
    "h", "hgt", "height",                        # height
    "disp", "displ", "displace", "displacement", # displacement
    "g", "gl", "gloss", "glossiness",            # gloss
    "r", "rgh", "rough", "roughness",            # roughness
    "s", "spc", "spec", "specular",              # specular
    "m", "mtl", "metal", "metalness",            # metalness / mask
    "ao", "occ", "occlusion", "cavity",          # occlusion
    "mask", "msk", "opac", "opacity",            # mask / opacity
    "refl", "reflect", "reflection",             # reflection
    "ior", "tr", "translucency", "orm", "rma",   # ior / translucency / packed
))

PRESETS = [512, 1024, 2048, 4096]


@dataclass
class Settings:
    # --- input / output ---
    input_paths: list[str] = field(default_factory=list)   # files and/or folders
    output_dir: str = ""
    recursive: bool = True

    # --- sizing mode ---
    mode: str = "maxsize"          # "maxsize" | "percentage"
    color_max_edge: int = 2048     # cap longest edge of colour/8-bit maps
    percentage: float = 50.0       # used when mode == "percentage"
    min_size: int = 32             # never produce a long edge smaller than this
    force_pow2: bool = False       # snap target to nearest power of two

    # --- float / HDR maps (EXR/HDR) handled separately ---
    float_policy: str = "skip"     # "skip" (copy as-is) | "resize"
    float_max_edge: int = 4096     # cap when float_policy == "resize"

    # --- encoding ---
    jpeg_quality: int = 90         # 1..100
    png_compression: int = 6       # 0..9

    # --- quality ---
    color_filter: str = "lanczos3"
    data_filter: str = "lanczos3"

    # --- behaviour ---
    overwrite: bool = False        # re-process even if proxy already exists
    workers: int = 0               # 0 = auto (cpu count)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def validate(self) -> list[str]:
        errs = []
        if not self.input_paths:
            errs.append("No input files or folders selected.")
        if not self.output_dir:
            errs.append("No output folder selected.")
        if self.output_dir and any(
            os.path.normcase(os.path.abspath(self.output_dir)) ==
            os.path.normcase(os.path.abspath(p)) for p in self.input_paths
        ):
            errs.append("Output folder must differ from the input folder.")
        if self.mode not in ("maxsize", "percentage"):
            errs.append(f"Unknown mode: {self.mode}")
        if self.mode == "percentage" and not (1 <= self.percentage <= 100):
            errs.append("Percentage must be between 1 and 100.")
        if self.jpeg_quality < 1 or self.jpeg_quality > 100:
            errs.append("JPEG quality must be 1..100.")
        return errs
