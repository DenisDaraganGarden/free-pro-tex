"""Find the largest-dimension images and any RGBA (4-channel) files."""
import sys
sys.path.insert(0, r"D:\04_PROGRAMS_AND_PLUGINS\APPS\TexProxy\src")
from texproxy.scanner import collect_files, analyze

root = r"D:\01_PROJECTS\3DS_MAX\TASHKENT\3D_MAX\NEW_TASHKENT"
recs = analyze(collect_files([root]))

print("=== TOP 10 by pixel count ===")
for r in sorted(recs, key=lambda x: x["width"] * x["height"], reverse=True)[:10]:
    mp = r["width"] * r["height"] / 1e6
    print(f"  {mp:7.1f} MP  {r['width']}x{r['height']} {r['nchannels']}ch {r['fmt']:<6} "
          f"{r['bytes']/1e6:7.1f}MB  {r['path'].split(chr(92))[-1][:45]}")

print("\n=== 4-channel (RGBA / alpha) files ===")
rgba = [r for r in recs if r["nchannels"] >= 4]
print(f"  count={len(rgba)}")
for r in rgba[:8]:
    print(f"  {r['width']}x{r['height']} {r['nchannels']}ch {r['fmt']:<6} {r['path'].split(chr(92))[-1][:50]}")

print("\n=== channel distribution ===")
from collections import Counter
c = Counter(r["nchannels"] for r in recs if r["ok"])
for k in sorted(c):
    print(f"  {k}ch: {c[k]}")
