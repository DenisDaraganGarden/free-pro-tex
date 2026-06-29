"""Re-read a TexProxy output folder and confirm validity + classification."""
import json
import os
import sys

import OpenImageIO as oiio

out = sys.argv[1] if len(sys.argv) > 1 else "."
m = json.load(open(os.path.join(out, "texproxy_manifest.json"), encoding="utf-8"))

print("classification + result:")
for e in m["entries"]:
    name = os.path.basename(e["original"])
    print(f"  {name[:42]:<42} data={str(e['is_data']):<5} {e['status']:<7} "
          f"{e['orig_w']}x{e['orig_h']} -> {e['new_w']}x{e['new_h']}")

print("\nre-read OUTPUT files to confirm validity/format:")
bad = 0
for e in m["entries"]:
    p = e["proxy"]
    if e["status"] == "error":
        continue
    if not os.path.exists(p):
        print("  MISSING", p)
        bad += 1
        continue
    inp = oiio.ImageInput.open(p)
    if inp is None:
        print("  UNREADABLE", p, oiio.geterror())
        bad += 1
        continue
    s = inp.spec()
    inp.close()
    cs = s.get_string_attribute("oiio:ColorSpace") or "-"
    comp = s.get_string_attribute("compression") or "-"
    print(f"  {os.path.basename(p)[:42]:<42} {s.width}x{s.height} {s.nchannels}ch "
          f"{str(s.format):<6} cs={cs:<22} comp={comp}")

print("\nBAD:", bad)
