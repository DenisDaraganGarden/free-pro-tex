"""Discover texture files from a mix of files/folders and read their headers."""
from __future__ import annotations

import os

from .settings import SUPPORTED_EXTS
from .imageops import read_info


def collect_files(input_paths: list[str], recursive: bool = True) -> list[str]:
    """Expand files + folders into a de-duplicated, sorted list of texture files."""
    found: set[str] = set()
    for p in input_paths:
        if os.path.isfile(p):
            if os.path.splitext(p)[1].lower() in SUPPORTED_EXTS:
                found.add(os.path.abspath(p))
        elif os.path.isdir(p):
            if recursive:
                for root, _dirs, files in os.walk(p):
                    for f in files:
                        if os.path.splitext(f)[1].lower() in SUPPORTED_EXTS:
                            found.add(os.path.abspath(os.path.join(root, f)))
            else:
                for f in os.listdir(p):
                    fp = os.path.join(p, f)
                    if os.path.isfile(fp) and os.path.splitext(f)[1].lower() in SUPPORTED_EXTS:
                        found.add(os.path.abspath(fp))
    return sorted(found)


def common_root(paths: list[str]) -> str:
    """Common parent dir of all paths (for mirroring structure in the output)."""
    if not paths:
        return ""
    if len(paths) == 1:
        return os.path.dirname(paths[0])
    try:
        cp = os.path.commonpath(paths)
    except ValueError:           # paths on different drives
        return os.path.dirname(paths[0])
    return cp if os.path.isdir(cp) else os.path.dirname(cp)


def analyze(files: list[str]) -> list[dict]:
    """Read headers for every file; returns a record per file."""
    records = []
    for f in files:
        info = read_info(f)
        try:
            size = os.path.getsize(f)
        except OSError:
            size = 0
        records.append({
            "path": f,
            "ext": info.ext,
            "ok": info.ok,
            "error": info.error,
            "width": info.width,
            "height": info.height,
            "nchannels": info.nchannels,
            "fmt": info.fmt,
            "colorspace": info.colorspace,
            "bytes": size,
        })
    return records


def summarize(records: list[dict]) -> dict:
    """Aggregate counts/sizes by extension for the analysis panel."""
    by_ext: dict[str, dict] = {}
    total_bytes = 0
    total_files = 0
    for r in records:
        if not r["ok"]:
            continue
        e = r["ext"]
        d = by_ext.setdefault(e, {"count": 0, "bytes": 0, "max_edge": 0})
        d["count"] += 1
        d["bytes"] += r["bytes"]
        d["max_edge"] = max(d["max_edge"], max(r["width"], r["height"]))
        total_bytes += r["bytes"]
        total_files += 1
    return {
        "by_ext": by_ext,
        "total_files": total_files,
        "total_bytes": total_bytes,
        "errors": [r for r in records if not r["ok"]],
    }
