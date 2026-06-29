# FREE PRO TEX — 3ds Max integration (`FreeProTex.ms`)

**Tagline:** *NoLicense*
**Target:** 3ds Max 2026, Corona renderer, Windows
**Version:** 1.0.0

This MaxScript tool pairs with the **TexProxy** Windows app. TexProxy downscales
your scene textures into a separate output folder (it never touches the
originals) and writes a JSON manifest `texproxy_manifest.json`. This script reads
that manifest inside 3ds Max and lets you flip the whole scene between **light
proxies** (fast viewport / IPR) and **full-res originals** (final render) with
one click — or fully automatically at render time.

---

## 1. What you get

A small floating window with:

| Control | What it does |
|---|---|
| **1) Pick manifest…** | Choose `texproxy_manifest.json`, parse it, load the original ⇄ proxy mapping. |
| **Dry run** (checkbox) | When ON, the two Switch buttons only *report* what they would change. Nothing is modified. |
| **2) Switch to Proxies** | Repoint every matching bitmap in the scene to its light proxy. |
| **3) Restore Originals** | Repoint everything back to the full-size originals. |
| **Use Originals on Render** (checkbox) | Keep proxies in the viewport, but automatically swap to originals for the **final render**, then swap back. |
| **Force restore proxies** | Safety button: if a render crashed mid-swap and the scene is stuck on originals, click this to get back to proxies. |

A summary is printed to the **MAXScript Listener** after every action
(found / switched / already-target / no-match / errors), plus the first ~12
concrete `old → new` examples.

---

## 2. Install — three options

### Option A — Run once (quickest, per session)
1. `Scripting` menu → **Run Script…**
2. Pick `FreeProTex.ms`.
3. The window opens immediately.

### Option B — Drag & drop
Drag `FreeProTex.ms` from Windows Explorer onto a Max viewport. Same result as
Run Script: it evaluates and opens the window.

### Option C — Toolbar button (persistent, recommended)
1. Run the script once (Option A or B). This registers a macro in the category
   **FREE PRO TEX**.
2. `Customize` → **Customize User Interface…** → **Toolbars** tab.
3. Set **Category** to **FREE PRO TEX**.
4. Drag the **FREE PRO TEX** action onto any toolbar. A button labelled
   **FREE PRO TEX** appears.
5. Click it any time to (re)open the window.

> To auto-load on every Max start, copy `FreeProTex.ms` into your
> `…\scripts\startup\` folder (e.g.
> `C:\Users\<you>\AppData\Local\Autodesk\3dsMax\2026 - 64bit\ENU\scripts\startup\`).
> It will register the macro and the file-open safety callback automatically; it
> will **not** force the window open in that case unless you keep the auto-open
> line — for startup use you may comment out the final `createDialog` block.

---

## 3. SAFE step-by-step test procedure (do this on a COPY first)

> **Always test on a copy of a scene.** The tool changes bitmap file paths in
> the scene. Originals on disk are never modified, but the *scene file* is.

1. **Make a copy** of a real `.max` scene that uses textures covered by your
   manifest. Open the copy.
2. **Save** it once (so you have a clean restore point), then keep working on
   this copy.
3. Open the tool (Option A/B/C).
4. Click **1) Pick manifest…** and select your
   `…\_verify_out\texproxy_manifest.json`. The label should read
   `Mapping: N pairs loaded` (N ≈ 1832 for the verify sample).
5. **Tick “Dry run”.** Click **2) Switch to Proxies**. Read the Listener:
   - `bitmaps found` should be > 0.
   - `switched (would)` shows how many *would* change.
   - `no match in manifest` = bitmaps not described by the manifest (expected for
     any texture you didn’t process).
   - `errors/missing` = a target proxy file that doesn’t exist on disk (should be 0).
6. **Untick “Dry run”.** Click **2) Switch to Proxies** for real. The viewport
   bitmaps now point at the small proxies. Spin the view / open a material in the
   editor to confirm it looks right and feels lighter.
7. Click **3) Restore Originals**. Confirm the Listener reports the same count
   switched back, and the maps now point at the full-size files.
8. Press **2) Switch to Proxies** **twice in a row.** The second press should
   report `already target` for everything and `switched = 0` — this proves the
   tool is **idempotent** (no double-apply, no lost mapping).
9. **Render-swap test:**
   - Click **2) Switch to Proxies** (be on proxies).
   - Tick **Use Originals on Render**.
   - Do a quick **Render** (Corona). Watch the Listener: you should see
     `preRender → switching to ORIGINALS`, then after the frame
     `postRender → restoring PROXIES`.
   - After the render, confirm the viewport maps are back on **proxies**.
10. **Crash-safety test:** be on proxies, render-swap ON, start a render and
    **Cancel** it mid-way. The `failedRender` callback should restore proxies. If
    for any reason it didn’t (hard crash), reopen the tool / scene and the
    safety net auto-restores, or click **Force restore proxies**.
11. When satisfied, repeat on your real scene.

---

## 4. How the render-swap works (and why it’s safe)

- **Viewport** stays on proxies the whole time you work (fast, low RAM).
- When you start a render, a `#preRender` callback swaps the proxied maps up to
  the **originals** so the final image is full quality.
- A `#postRender` callback (and `#failedRender` for cancel/crash) swaps them back
  down to **proxies**.
- **State tracking:** a persistent global `FPT_state` is `#proxy` or `#original`.
  A persistent global `FPT_renderSwapActive` records whether the feature is on.
- **Safety net:** if a render is interrupted and the post callback never fires,
  the scene is stuck on originals. The next time you open the tool, open the
  scene (`#filePostOpen` callback), or untick the render checkbox, the tool
  notices `state == #original` while render-swap is active and **restores
  proxies automatically**. The **Force restore proxies** button does it on demand.
- **No duplicate callbacks:** render callbacks use the id `#FreeProTex_Render`
  and the file-open callback uses `#FreeProTex_File`. Each registration removes
  its own id first, so re-running the script or toggling the checkbox never
  stacks duplicate callbacks, and toggling render-swap never disturbs the
  file-open handler.

---

## 5. How matching works

- A bitmap is matched to the manifest by **normalized absolute path**
  (forward slashes → backslashes, trimmed, lower-cased — Windows is
  case-insensitive).
- **Fallback:** if the absolute path isn’t found but the **filename** is unique
  across the whole manifest, it matches by filename. Ambiguous filenames are
  **not** matched (to avoid linking the wrong texture).
- Before any repoint, the target file’s existence is verified with
  `doesFileExist`; missing targets are counted as errors and **not** applied.
- UTF-8 / Cyrillic paths (e.g. `…6 мая 2026 г.…png`) are handled because the
  manifest is parsed with Python’s `json` (UTF-8 native) and read back through a
  UTF-8 `StreamReader`.

---

## 6. Where the mapping is stored

Two layers, so **Restore works even without the manifest file**:

1. **In RAM:** persistent global `FPT_map` (array of `#(proxy, original)` pairs).
2. **In the scene:** a single hidden, frozen `Point` helper named **`FPT_DATA`**
   holds the mapping in its user-property buffer (one `proxy <TAB> original` pair
   per line). This survives Save/Reopen, so you can press **Restore Originals**
   on a previously-proxied scene even if the manifest has moved or been deleted.

You can safely ignore the `FPT_DATA` helper; it is hidden and frozen and has no
effect on the render. Deleting it just means Restore must re-read the manifest.

---

## 7. Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| `Mapping: 0 pairs loaded` after picking a file | Wrong file, or parse failed. Check the Listener for `python parse failed` / `dotNet JSON parse failed`. Make sure you picked `texproxy_manifest.json`. |
| `no match in manifest` is high | Those bitmaps aren’t in the manifest (you didn’t process them with TexProxy), or the scene paths differ from the originals the manifest recorded. Re-run TexProxy over the same source folders, or check that the scene was Collected against the same originals. |
| `errors/missing` > 0 | The target proxy/original file doesn’t exist on disk. Confirm the `_verify_out` proxy folder is intact and on the same drive letter as recorded in the manifest. |
| Render didn’t use originals | Was **Use Originals on Render** ticked *before* you hit render? Was the scene on **proxies** at render start? Check the Listener for the `preRender` line. |
| Scene stuck on originals after a crash | Click **Force restore proxies**, or just reopen the tool/scene — the safety net restores proxies. |
| V-Ray maps not switching | V-Ray classes are only swept if the V-Ray plugin is loaded. Corona + standard Bitmaptexture are always covered. |
| Window won’t open from toolbar | Re-run `FreeProTex.ms` once to re-register the macro, then re-add the button. |

---

## 8. Known limitations (verify in Max)

- **Local rendering only.** Distributed rendering and Backburner/network slaves
  run separate Max instances that do **not** load this tool. They render whatever
  path is saved in the file at submit time.
  - For a **farm final render**, click **Restore Originals** *before* submitting.
  - For **farm proxy/draft renders**, click **Switch to Proxies** before
    submitting.
  - Do **not** rely on the render-swap callbacks for network jobs.
- **Covered map classes:** `Bitmaptexture`, `CoronaBitmap`, and (if loaded)
  `VRayBitmap` / `VRayHDRI`. Other custom bitmap plugins are swept generically,
  but the exact filename property name should be verified in Max if a class is
  missed. Procedural / Substance / IES maps are intentionally ignored (no single
  on-disk bitmap to swap).
- **Property names** (`.filename`, `.bitmap.filename`, `.HDRIMapName`) are
  written defensively but should be confirmed against the exact Corona / V-Ray
  build in use.
- **Environment & render-element bitmaps** are included via
  `getClassInstances … target:#all`; confirm your specific environment setup is
  caught (the dry-run count is the easy check).
- The tool assumes proxy and original share the **same basename** (TexProxy
  guarantees this) and that proxies for `copied`/`skipped` entries exist on disk
  (they do).

---

## 9. Things the main developer must verify inside 3ds Max

1. **JSON parsing:** confirm the bundled `python` interface is present
   (`python.Execute` works) in this 2026 build; otherwise the dotNet
   `JavaScriptSerializer` fallback kicks in — verify it parses the ~1 MB manifest
   (the `MaxJsonLength` cap is raised in code).
2. **Corona filename property:** verify whether `CoronaBitmap` exposes
   `.filename` directly or only `.bitmap.filename` in the installed build; the
   code tries both.
3. **`#failedRender` callback name:** confirm it exists in 2026; it’s wrapped in
   `try()` so its absence is harmless, but the crash-restore path depends on it
   (the file-open / manual safety net covers the rest).
4. **Closure scope:** the global functions/rollout reference struct locals
   (`FPT_Core`, callback ids) via closure — confirm callbacks fire correctly
   after a fresh Max restart with the startup-folder install.
5. **Dockability:** the spec mentions dockable; this build uses a floating
   `createDialog`. Convert to a `CUI dialog`/`.NET dock` later if true docking is
   required.
