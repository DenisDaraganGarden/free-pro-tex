"""Entry point for the FREE PRO TEX GUI (dev run and PyInstaller target).

Hidden self-test mode (used to verify the frozen build end-to-end):
    FreeProTex.exe --selftest <logfile>
runs a tiny multiprocessing batch through OpenImageIO and writes a report,
then exits without opening the GUI.
"""
import multiprocessing
import os
import sys

# make the package importable both in dev and when frozen
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))


def _selftest(logpath: str):
    import tempfile
    import numpy as np
    import OpenImageIO as oiio
    from OpenImageIO import ImageBuf
    from texproxy.settings import Settings
    from texproxy.processor import run
    from texproxy.imageops import _srgb_to_linear, is_data_map

    def linear_avg(path):
        b = ImageBuf(path)
        px = b.get_pixels(oiio.FLOAT).astype(np.float64)
        if px.ndim == 2:
            px = px[..., None]
        lin = _srgb_to_linear(np.clip(px, 0, 1))
        return [float(lin[..., c].mean()) for c in range(min(3, px.shape[2]))]

    root = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT"
    samples = [
        os.path.join(root, "AET_FIELD_Summer-07.jpg"),               # colour
        os.path.join(root, "MT_Taxodium_mucronatum_Trunk_normal.jpg"),  # data (long word)
        os.path.join(root, "Wooden_Outdoor_Dining_cmppmax_v2_11_4_1_n.jpg"),  # data (_n short token)
        os.path.join(root, "tf1jejno_8K_Displacement.exr"),          # float
    ]
    samples = [s for s in samples if os.path.exists(s)]
    # classification check for the short-token normal map
    n_map = os.path.join(root, "Wooden_Outdoor_Dining_cmppmax_v2_11_4_1_n.jpg")
    out = os.path.join(tempfile.gettempdir(), "fpt_selftest_out")
    st = Settings(input_paths=samples, output_dir=out, color_max_edge=1024,
                  float_policy="skip", workers=3, overwrite=True)
    lines = [f"OIIO {oiio.__version__}", f"frozen={getattr(sys, 'frozen', False)}",
             f"samples={len(samples)}"]
    if os.path.exists(n_map):
        isd = is_data_map(n_map, "")
        lines.append(f"_n normal classified is_data={isd} "
                     f"({'OK' if isd else 'FAIL - short token not detected'})")
    m = run(st)
    s = m["summary"]
    lines.append(f"summary: resized={s.get('resized')} copied={s.get('copied')} "
                 f"errors={s.get('error')} saved={s['saved_bytes']}")
    # colour correctness: a correct linear-light downscale preserves the LINEAR
    # average (NOT the sRGB average, which legitimately shifts via Jensen).
    col = next((e for e in m["entries"] if e["status"] == "resized" and not e["is_data"]), None)
    if col:
        sa = linear_avg(col["original"])
        da = linear_avg(col["proxy"])
        drift = max(abs(a - b) for a, b in zip(sa, da))
        lines.append(f"linear-light avg drift={drift:.4f} "
                     f"({'OK - linear-light correct' if drift < 0.01 else 'FAIL - linearization broken'})")
    for e in m["entries"]:
        lines.append(f"  {e['status']:<8} {os.path.basename(e['original'])[:40]} "
                     f"{e['orig_w']}x{e['orig_h']}->{e['new_w']}x{e['new_h']}")
    with open(logpath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    multiprocessing.freeze_support()   # MUST run before our own arg handling
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        _selftest(sys.argv[2])
        sys.exit(0)
    from texproxy.gui import main
    main()
