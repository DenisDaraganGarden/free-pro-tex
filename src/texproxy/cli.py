"""Command-line entry point for TexProxy (engine testing + headless batch use).

Examples:
  python -m texproxy.cli analyze  "D:\\path\\to\\textures"
  python -m texproxy.cli run "D:\\in" -o "D:\\out" --max 2048 --float-policy skip
"""
from __future__ import annotations

import argparse
import sys
import time

from .settings import Settings
from .scanner import collect_files, analyze, summarize
from .processor import plan_jobs, run, common_root


def _fmt_mb(b: int) -> str:
    return f"{b / (1024 * 1024):,.1f} MB"


def cmd_analyze(args):
    files = collect_files(args.inputs, recursive=not args.no_recursive)
    print(f"Found {len(files)} texture files. Reading headers...")
    records = analyze(files)
    s = summarize(records)
    print("\n=== BY FORMAT ===")
    for ext, d in sorted(s["by_ext"].items(), key=lambda kv: -kv[1]["bytes"]):
        print(f"  {ext:<6} count={d['count']:<5} {_fmt_mb(d['bytes']):>12}  max_edge={d['max_edge']}")
    print(f"\nTotal: {s['total_files']} files, {_fmt_mb(s['total_bytes'])}")
    if s["errors"]:
        print(f"\n!! {len(s['errors'])} unreadable file(s):")
        for r in s["errors"][:10]:
            print("   ", r["path"], "-", r["error"])


def cmd_run(args):
    st = Settings(
        input_paths=args.inputs,
        output_dir=args.output,
        recursive=not args.no_recursive,
        mode="percentage" if args.percent else "maxsize",
        color_max_edge=args.max,
        percentage=args.percent or 50.0,
        min_size=args.min_size,
        force_pow2=args.pow2,
        float_policy=args.float_policy,
        float_max_edge=args.float_max,
        jpeg_quality=args.jpeg_quality,
        overwrite=args.overwrite,
        workers=args.workers,
    )
    errs = st.validate()
    if errs:
        print("Settings errors:")
        for e in errs:
            print("  -", e)
        sys.exit(2)

    t0 = time.time()
    state = {"last": 0}

    def progress(done, total, r):
        pct = int(done * 100 / total) if total else 100
        if pct != state["last"]:
            state["last"] = pct
            print(f"\r  [{pct:3d}%] {done}/{total}  {r['status']:<8} {r['rel'][:50]}",
                  end="", flush=True)

    m = run(st, progress=progress)
    print()
    s = m["summary"]
    print("\n=== DONE ===")
    print(f"  files:   {s['files']}")
    print(f"  resized: {s.get('resized', 0)}  copied: {s.get('copied', 0)}  "
          f"skipped: {s.get('skipped', 0)}  errors: {s.get('error', 0)}")
    print(f"  size:    {_fmt_mb(s['orig_bytes'])} -> {_fmt_mb(s['new_bytes'])}  "
          f"(saved {_fmt_mb(s['saved_bytes'])}, "
          f"{100 * s['saved_bytes'] / s['orig_bytes'] if s['orig_bytes'] else 0:.0f}%)")
    print(f"  time:    {time.time() - t0:.1f}s")
    print(f"  manifest: {m['output_dir']}\\texproxy_manifest.json")
    if s.get("error"):
        print("\n  Errors:")
        for e in m["entries"]:
            if e["status"] == "error":
                print("   ", e["original_rel"], "-", e["error"])


def build_parser():
    p = argparse.ArgumentParser(prog="texproxy", description="Safe batch texture downscaler.")
    sub = p.add_subparsers(dest="cmd", required=True)

    pa = sub.add_parser("analyze", help="scan inputs and report formats/sizes")
    pa.add_argument("inputs", nargs="+")
    pa.add_argument("--no-recursive", action="store_true")
    pa.set_defaults(func=cmd_analyze)

    pr = sub.add_parser("run", help="downscale textures into an output folder")
    pr.add_argument("inputs", nargs="+")
    pr.add_argument("-o", "--output", required=True)
    pr.add_argument("--max", type=int, default=2048, help="max long edge for colour maps")
    pr.add_argument("--percent", type=float, default=0.0, help="percentage mode (overrides --max)")
    pr.add_argument("--min-size", type=int, default=32)
    pr.add_argument("--pow2", action="store_true")
    pr.add_argument("--float-policy", choices=["skip", "resize"], default="skip")
    pr.add_argument("--float-max", type=int, default=4096)
    pr.add_argument("--jpeg-quality", type=int, default=90)
    pr.add_argument("--overwrite", action="store_true")
    pr.add_argument("--workers", type=int, default=0)
    pr.add_argument("--no-recursive", action="store_true")
    pr.set_defaults(func=cmd_run)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
