"""Planning + parallel execution of a TexProxy run, plus manifest writing."""
from __future__ import annotations

import os
import stat
import shutil
import time
import datetime
from concurrent.futures import ProcessPoolExecutor, as_completed

from . import __version__, APP_NAME
from .settings import Settings, FLOAT_EXTS
from .imageops import is_data_map, compute_target, process_image
from .scanner import collect_files, common_root, analyze

MANIFEST_NAME = "texproxy_manifest.json"


# ---------------------------------------------------------------- planning ---

def plan_jobs(records: list[dict], st: Settings, root: str) -> list[dict]:
    """Turn analysis records into concrete jobs (resize / copy / skip)."""
    jobs: list[dict] = []
    for r in records:
        src = r["path"]
        rel = os.path.relpath(src, root) if root else os.path.basename(src)
        dst = os.path.join(st.output_dir, rel)
        ext = r["ext"]
        is_data = is_data_map(src, r["colorspace"])

        job = {
            "src": src, "dst": dst, "rel": rel, "ext": ext,
            "orig_w": r["width"], "orig_h": r["height"],
            "orig_bytes": r["bytes"], "is_data": is_data,
            "fmt": r["fmt"], "colorspace": r["colorspace"],
            "jpeg_quality": st.jpeg_quality, "png_compression": st.png_compression,
            "ok": r["ok"], "error": r["error"],
        }

        if not r["ok"]:
            job["action"] = "error"
            jobs.append(job)
            continue

        is_float = ext in FLOAT_EXTS

        # decide sizing rule
        if is_float and st.float_policy == "skip":
            job.update(action="copy", new_w=r["width"], new_h=r["height"],
                       filtername=st.data_filter)
            jobs.append(job)
            continue

        max_edge = st.float_max_edge if is_float else st.color_max_edge
        nw, nh = compute_target(
            r["width"], r["height"], mode=st.mode, max_edge=max_edge,
            percentage=st.percentage, min_size=st.min_size, force_pow2=st.force_pow2,
        )

        if nw >= r["width"] and nh >= r["height"]:
            job.update(action="copy", new_w=r["width"], new_h=r["height"],
                       filtername=st.data_filter)
        else:
            job.update(action="resize", new_w=nw, new_h=nh,
                       filtername=st.data_filter if is_data else st.color_filter)

        # honour overwrite=False
        if not st.overwrite and os.path.exists(dst):
            job["action_planned"] = job["action"]
            job["action"] = "skip"

        jobs.append(job)
    return jobs


# ----------------------------------------------------------------- worker ---

def _worker(job: dict) -> dict:
    """Runs in a child process. Performs one job and returns a result dict."""
    res = {
        "src": job["src"], "dst": job["dst"], "rel": job["rel"],
        "ext": job["ext"], "is_data": job["is_data"], "fmt": job["fmt"],
        "orig_w": job["orig_w"], "orig_h": job["orig_h"],
        "orig_bytes": job["orig_bytes"], "new_w": job.get("new_w", 0),
        "new_h": job.get("new_h", 0), "new_bytes": 0,
        "status": job["action"], "error": "",
    }
    try:
        action = job["action"]
        if action == "error":
            res["error"] = job.get("error", "unreadable")
            return res
        if action == "skip":
            res["new_bytes"] = os.path.getsize(job["dst"]) if os.path.exists(job["dst"]) else 0
            res["new_w"], res["new_h"] = job.get("new_w", 0), job.get("new_h", 0)
            return res
        if action == "copy":
            os.makedirs(os.path.dirname(job["dst"]) or ".", exist_ok=True)
            shutil.copy2(job["src"], job["dst"])
            # copy2 also copies the read-only attribute; proxies must stay
            # writable so the user can manage/delete the proxy folder later.
            try:
                os.chmod(job["dst"], stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
            res["new_bytes"] = os.path.getsize(job["dst"])
            return res
        # resize
        ow, oh = process_image(
            job["src"], job["dst"], job["new_w"], job["new_h"],
            is_data=job["is_data"], filtername=job["filtername"],
            jpeg_quality=job["jpeg_quality"], png_compression=job["png_compression"],
        )
        res["new_w"], res["new_h"] = ow, oh
        res["new_bytes"] = os.path.getsize(job["dst"])
    except Exception as e:  # noqa: BLE001 - report, don't crash the batch
        res["status"] = "error"
        res["error"] = str(e)
    return res


# ------------------------------------------------------------------- run ---

def run(st: Settings, progress=None, should_cancel=None) -> dict:
    """Execute a full run. `progress(done, total, result)` is called per file.
    `should_cancel()` -> bool is polled to allow stopping. Returns the manifest.
    """
    t0 = time.time()
    files = collect_files(st.input_paths, st.recursive)
    records = analyze(files)
    root = common_root([r["path"] for r in records]) if records else ""
    jobs = plan_jobs(records, st, root)

    os.makedirs(st.output_dir, exist_ok=True)
    total = len(jobs)
    results: list[dict] = []
    workers = st.workers if st.workers > 0 else (os.cpu_count() or 4)
    workers = max(1, min(workers, 61))  # Windows ProcessPool hard cap

    cancelled = False
    if total:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(_worker, j): j for j in jobs}
            done = 0
            for fut in as_completed(futures):
                r = fut.result()
                results.append(r)
                done += 1
                if progress:
                    progress(done, total, r)
                if should_cancel and should_cancel():
                    cancelled = True
                    ex.shutdown(wait=False, cancel_futures=True)
                    break

    manifest = build_manifest(st, root, results, time.time() - t0, cancelled)
    write_manifest(st.output_dir, manifest)
    return manifest


# -------------------------------------------------------------- manifest ---

def build_manifest(st: Settings, root: str, results: list[dict],
                   elapsed: float, cancelled: bool) -> dict:
    entries = []
    counts = {"resized": 0, "copied": 0, "skipped": 0, "error": 0}
    orig_total = new_total = 0
    for r in results:
        status = {"resize": "resized", "copy": "copied",
                  "skip": "skipped", "error": "error"}.get(r["status"], r["status"])
        counts[status] = counts.get(status, 0) + 1
        orig_total += r.get("orig_bytes", 0)
        new_total += r.get("new_bytes", 0)
        entries.append({
            "original": r["src"],
            "original_rel": r["rel"],
            "proxy": r["dst"],
            "status": status,
            "is_data": r["is_data"],
            "format": r["ext"].lstrip("."),
            "orig_w": r["orig_w"], "orig_h": r["orig_h"],
            "new_w": r["new_w"], "new_h": r["new_h"],
            "orig_bytes": r["orig_bytes"], "new_bytes": r["new_bytes"],
            "error": r["error"] or None,
        })
    return {
        "version": 1,
        "tool": f"{APP_NAME} {__version__}",
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "elapsed_sec": round(elapsed, 2),
        "cancelled": cancelled,
        "common_root": root,
        "output_dir": os.path.abspath(st.output_dir),
        "settings": st.to_dict(),
        "summary": {
            "files": len(entries),
            **counts,
            "orig_bytes": orig_total,
            "new_bytes": new_total,
            "saved_bytes": orig_total - new_total,
        },
        "entries": entries,
    }


def write_manifest(output_dir: str, manifest: dict) -> str:
    import json
    path = os.path.join(output_dir, MANIFEST_NAME)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return path
