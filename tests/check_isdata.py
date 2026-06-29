import json, os, re, sys
from collections import Counter
m = json.load(open(os.path.join(sys.argv[1], "texproxy_manifest.json"), encoding="utf-8"))
e = m["entries"]
isd = Counter(x["is_data"] for x in e)
print("is_data tally:", dict(isd))

def find(sub):
    return [x for x in e if sub.lower() in os.path.basename(x["original"]).lower()]

for label, sub in [("_n normal (Wooden..._n)", "cmppmax_v2_11_4_1_n"),
                   ("interior diffuse", "interior"),
                   ("a _g gloss", "_11_4_1_g")]:
    for x in find(sub)[:2]:
        print(f"  {label}: is_data={x['is_data']}  {os.path.basename(x['original'])[:50]}")

# how many short-token data maps (last token single/short) are flagged data vs color
short = {"n","g","b","h","r","s","m","nor","nrm"}
mis = []
for x in e:
    stem = os.path.splitext(os.path.basename(x["original"]))[0].lower()
    lt = [t for t in re.split(r"[ _\-.()]+", stem) if t]
    lt = lt[-1] if lt else ""
    if lt in short and not x["is_data"]:
        mis.append(os.path.basename(x["original"]))
print(f"short-token maps flagged COLOR (would be wrong in old build): {len(mis)}")
for n in mis[:8]:
    print("   ", n)
