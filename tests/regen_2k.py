"""Safely regenerate the user's NEW_TASHKENT\\2K proxy folder with the FINAL engine.

- Reads the OLD 2K manifest to get the exact original source files (faithful scope).
- Deletes ONLY the 2K subfolder (hard guards so the main texture folder is safe).
- Re-runs with the same settings the user used (max 2048, jpeg 100, float skip).
- Reports the result + confirms the previously-misclassified normal/gloss maps
  are now treated as data.
"""
import json
import os
import shutil
import stat
import sys
import time


def close_explorer_on(path):
    """Close any Explorer window showing `path` (releases thumbnail handles)."""
    try:
        import win32com.client  # may be absent
    except Exception:
        try:
            import comtypes.client  # noqa: F401
        except Exception:
            return
    try:
        import win32com.client
        sh = win32com.client.Dispatch("Shell.Application")
        target = os.path.normcase(os.path.normpath(path))
        for w in list(sh.Windows()):
            try:
                loc = w.LocationURL or ""
                from urllib.parse import unquote, urlparse
                p = os.path.normcase(os.path.normpath(unquote(urlparse(loc).path).lstrip("/")))
                if p == target:
                    w.Quit()
            except Exception:
                pass
    except Exception:
        pass


def _onerr(func, path, exc):
    """rmtree error handler: clear read-only attribute and retry."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass

sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
from texproxy.settings import Settings
from texproxy.processor import run
from texproxy.imageops import is_data_map

PROJECT = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT"
TARGET = os.path.join(PROJECT, "2K")


def guarded_delete(path):
    norm = os.path.normpath(path)
    parent = os.path.dirname(norm)
    # HARD safety: only ever delete a folder literally named "2K" whose parent
    # is "NEW_TASHKENT". Never the project/textures folder itself.
    assert os.path.basename(norm).lower() == "2k", f"refuse: not a 2K folder: {norm}"
    assert os.path.basename(parent).lower() == "new_tashkent", f"refuse: parent not NEW_TASHKENT: {parent}"
    assert os.path.isdir(norm), f"not a directory: {norm}"
    print(f"deleting old proxy folder: {norm}")
    close_explorer_on(norm)
    shutil.rmtree(norm, onerror=_onerr)
    if os.path.exists(norm):
        # second pass after clearing read-only on everything
        for r, ds, fs in os.walk(norm):
            for n in fs:
                try:
                    os.chmod(os.path.join(r, n), stat.S_IWRITE)
                except OSError:
                    pass
        shutil.rmtree(norm, onerror=_onerr)
    print("  deleted:", not os.path.exists(norm))


def main():
    man = os.path.join(TARGET, "texproxy_manifest.json")
    if not os.path.exists(man):
        print("No existing 2K manifest found; aborting to stay safe.")
        sys.exit(1)
    old = json.load(open(man, encoding="utf-8"))
    originals = [e["original"] for e in old["entries"]]
    # sanity: none of the originals must live inside the 2K folder we will delete
    bad = [o for o in originals if os.path.normcase(os.path.normpath(TARGET)) in os.path.normcase(os.path.normpath(o))]
    assert not bad, f"originals point inside 2K?! {bad[:3]}"
    print(f"old manifest: {len(originals)} source files, settings={old.get('settings')}")
    missing = [o for o in originals if not os.path.exists(o)]
    print(f"source files still present: {len(originals) - len(missing)} / {len(originals)} (missing {len(missing)})")
    originals = [o for o in originals if os.path.exists(o)]

    guarded_delete(TARGET)

    st = Settings(
        input_paths=originals,
        output_dir=TARGET,
        recursive=False,
        mode="maxsize", color_max_edge=2048,
        float_policy="skip",
        jpeg_quality=100,      # match the user's original 2K run
        force_pow2=False,
        overwrite=True,
        workers=0,
    )
    t0 = time.time()
    state = {"p": -1}

    def prog(d, t, r):
        p = int(d * 100 / t) if t else 100
        if p != state["p"]:
            state["p"] = p
            print(f"\r  [{p:3d}%] {d}/{t}", end="", flush=True)

    m = run(st, progress=prog)
    print()
    s = m["summary"]
    print(f"DONE in {time.time()-t0:.0f}s: resized={s['resized']} copied={s['copied']} "
          f"errors={s['error']}  {s['orig_bytes']/1e6:.0f}MB -> {s['new_bytes']/1e6:.0f}MB "
          f"(saved {100*s['saved_bytes']/s['orig_bytes']:.0f}%)")

    # confirm the classification fix landed
    isd_true = sum(1 for e in m["entries"] if e["is_data"])
    print(f"classified as data now: {isd_true} (was 621 in the old build)")
    for name in ("cmppmax_v2_11_4_1_n", "Grass_01_Leaf_01-Nrm", "cmppmax_v2_11_4_1_g"):
        hit = next((e for e in m["entries"] if name.lower() in os.path.basename(e["original"]).lower()), None)
        if hit:
            print(f"  {os.path.basename(hit['original'])[:45]:<45} is_data={hit['is_data']}")


if __name__ == "__main__":
    main()
