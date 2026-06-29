import json, os, sys
from collections import Counter
out = sys.argv[1]
mp = os.path.join(out, "texproxy_manifest.json")
m = json.load(open(mp, encoding="utf-8"))
print("tool    :", m.get("tool"))
print("created :", m.get("created"))
print("elapsed :", m.get("elapsed_sec"), "s   cancelled:", m.get("cancelled"))
print("root    :", m.get("common_root"))
print("outdir  :", m.get("output_dir"))
st = m.get("settings", {})
print("settings:", {k: st.get(k) for k in
      ("mode","color_max_edge","percentage","float_policy","float_max_edge",
       "jpeg_quality","force_pow2","min_size","overwrite")})
s = m.get("summary", {})
print("summary :", s)
# status tally + any errors
stat = Counter(e["status"] for e in m["entries"])
print("statuses:", dict(stat))
errs = [e for e in m["entries"] if e["status"] == "error"]
print("errors  :", len(errs))
for e in errs[:10]:
    print("   !", e["original_rel"], "-", e.get("error"))
# sanity: any proxy missing on disk?
missing = [e for e in m["entries"] if not os.path.exists(e["proxy"])]
print("missing proxy files:", len(missing))
for e in missing[:10]:
    print("   MISSING", e["proxy"])
