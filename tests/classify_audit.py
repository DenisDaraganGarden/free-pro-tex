import sys, os, re
from collections import Counter
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
from texproxy.scanner import collect_files, analyze
from texproxy.imageops import is_data_map

root = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT"
files = collect_files([root])
print(f"collect_files returned: {len(files)}")
seen = {}
dups = 0
for f in files:
    k = os.path.normcase(f)
    seen[k] = seen.get(k, 0) + 1
    if seen[k] == 2:
        dups += 1
print(f"case-insensitive duplicate paths: {dups}")
recs = analyze(files)
data = color = 0
last_tok = Counter()
examples_data, examples_color = [], []
for r in recs:
    if not r["ok"]:
        continue
    isd = is_data_map(r["path"], r["colorspace"])
    name = os.path.basename(r["path"])
    stem = os.path.splitext(name)[0].lower()
    lt = [t for t in re.split(r"[ _\-.()]+", stem) if t]
    lt = lt[-1] if lt else ""
    if isd:
        data += 1
    else:
        color += 1
    last_tok[(lt, isd)] += 1

print(f"DATA={data}  COLOR={color}  total={data+color}")

# sanity: colour-channel suffixes must be COLOR; data suffixes must be DATA
def show(name_filter, label):
    hits = [r for r in recs if r["ok"] and name_filter(os.path.splitext(os.path.basename(r['path']))[0].lower())]
    if not hits: return
    wrong = [r for r in hits if (label=="data") != is_data_map(r["path"], r["colorspace"])]
    print(f"  {label:5} group '{name_filter.__name__}': {len(hits)} files, misclassified={len(wrong)}")
    for r in wrong[:4]:
        print("      !", os.path.basename(r["path"]))

def ends_d(s):   return re.split(r"[ _\-.()]+", s)[-1] in ("d","diff","diffuse","albedo","col","color","base","basecolor")
def ends_n(s):   return re.split(r"[ _\-.()]+", s)[-1] in ("n","nor","norm","normal","nrm")
def ends_g(s):   return re.split(r"[ _\-.()]+", s)[-1] in ("g","gloss","glossiness")
def has_normal(s): return "normal" in s

show(ends_d, "color")
show(ends_n, "data")
show(ends_g, "data")
show(has_normal, "data")

print("\nlast-token x is_data (top 25):")
for (tok, isd), n in last_tok.most_common(25):
    print(f"  {('DATA ' if isd else 'COLOR')} '{tok}'  x{n}")
