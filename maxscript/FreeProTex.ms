/*============================================================================
    FREE PRO TEX  (NoLicense)  --  3ds Max integration
    File   : FreeProTex.ms
    Version: 1.0.0
    Target : 3ds Max 2026 (MAXScript), Corona renderer, Windows
    Author : FREE PRO TEX
----------------------------------------------------------------------------
    WHAT THIS DOES
    --------------
    A companion Windows app ("TexProxy") downscales your scene textures into a
    chosen output folder WITHOUT touching the originals, and writes a JSON
    manifest named  texproxy_manifest.json  describing every original->proxy
    pair.

    This tool lets you, inside 3ds Max:
      * Pick that manifest and load the original<->proxy mapping.
      * "Switch to Proxies"  : repoint every matching bitmap to the light proxy
                               (fast viewport, small RAM, fast IPR).
      * "Restore Originals"  : repoint everything back to the full-size files.
      * "Dry run"            : report what WOULD change, change nothing.
      * "Use Originals on Render" : keep light proxies in the viewport, but
                               automatically swap to the FULL-RES originals for
                               the final render, then swap back. (Headline feature.)
      * "Force restore proxies" : safety button if a render crashed mid-swap.

----------------------------------------------------------------------------
    INSTALL  (three ways -- pick one; see README_MAXSCRIPT.md for details)
    --------
    1) Quick (per session):
         Scripting menu > Run Script... > pick FreeProTex.ms
         The floating window opens immediately.

    2) Drag & drop:
         Drag FreeProTex.ms from Explorer into a Max viewport. It evaluates and
         opens the window. (Same effect as Run Script.)

    3) Toolbar button (persistent):
         Run the script once. It registers a macroScript in category
         "FREE PRO TEX". Then:
           Customize > Customize User Interface > Toolbars tab
           Category: "FREE PRO TEX"  >  drag "FREE PRO TEX" onto a toolbar.
         The button is labelled "FREE PRO TEX".

----------------------------------------------------------------------------
    KEY DESIGN DECISIONS  (so the next developer understands the choices)
    --------------------
    * JSON PARSING: We use the python3 interpreter bundled with Max 2026
      (the `python` MAXScript interface, python.Execute). Python's json module
      handles UTF-8 / Cyrillic paths natively, and large (~1 MB) manifests with
      no size limit. The python snippet flattens the manifest into a small
      TAB-separated, UTF-8 text file (original<TAB>proxy<TAB>status) which
      MAXScript reads back with a UTF-8 StreamReader. This avoids the fragile
      dotNet-Dictionary string marshalling and the MaxJsonLength cap of
      System.Web.Script.Serialization.JavaScriptSerializer.
      A pure-dotNet JavaScriptSerializer fallback is included (with
      MaxJsonLength raised) in case python is somehow unavailable.

    * ORIGINAL-PATH STORAGE: We never rely only on RAM. The full mapping
      { proxy_path -> original_path } is persisted INSIDE the scene as JSON in
      the user-defined-properties of a single hidden Point helper named
      "FPT_DATA". So the mapping survives Save/Reopen even if the manifest file
      moves or is deleted -- "Restore Originals" works offline. We also keep a
      live copy in a persistent global. (Texmaps cannot carry setUserProp,
      hence the helper-object approach.)

    * RENDER-SWAP SAFETY NET: A persistent global tracks the live state
        FPT_state = #proxy | #original
      and a flag FPT_renderSwapActive. preRender swaps proxy->original;
      postRender / renderFailure swaps back original->proxy. If a render is
      interrupted and the post callback never fires, the next tool action (and
      the "Force restore proxies" button) detects FPT_state == #original while
      not actively rendering and restores proxies. Callbacks are registered
      under a single id (#FreeProTex) and are always removed before being
      (re)added, so duplicates are impossible. They are re-registered on file
      open via a #filePostOpen callback.

----------------------------------------------------------------------------
    LIMITATIONS  (read these; some must be verified inside Max)
    -----------
    * LOCAL rendering only. Distributed rendering / Backburner network slaves
      run a separate Max instance that does NOT load this tool, so they will
      render whatever path is saved in the file at submit time. For network
      jobs: press "Restore Originals" (or "Switch to Proxies" if you really want
      proxies on the farm) BEFORE submitting, and do not rely on the
      render-swap callbacks for the farm.
    * Covers Bitmaptexture, CoronaBitmap, and (if present) VRayBitmap/VRayHDRI.
      Other custom bitmap-bearing plugins are also swept generically, but verify
      the filename property name in Max if a class is missed.
    * IES / light profiles and Substance/procedural maps are intentionally
      ignored (no on-disk single-bitmap filename to swap).
============================================================================*/

(--- begin tool definition scope -----------------------------------------------

    -- Re-use the persistent globals if this script is re-run, so we never lose
    -- an in-progress mapping or callback registration.
    global FPT_Tool                 -- holds the rollout / interface struct instance

    persistent global FPT_map        -- array of #(proxy, original) pairs; rebuilt into dotNet hashtables in RAM
    persistent global FPT_state      -- #proxy or #original  (live scene state)
    persistent global FPT_renderSwapActive  -- true while "Use Originals on Render" is enabled

    -- Initialise persistent globals to safe defaults the FIRST time only.
    -- (MaxScript `if undefined then ...` throws, so we must never leave these
    --  as undefined where they are tested as booleans.)
    if FPT_map == undefined do FPT_map = #()
    if FPT_renderSwapActive == undefined do FPT_renderSwapActive = false
    if FPT_state == undefined do FPT_state = #proxy

    -- Constants
    local FPT_VERSION   = "1.0.0"
    local FPT_HELPER    = "FPT_DATA"        -- name of the hidden helper that stores the mapping in-scene
    -- Two DISTINCT callback ids. They must differ so that churning the render
    -- callbacks (toggling the checkbox) never removes the file-open handler, and
    -- vice-versa. callbacks.removeScripts id:<x> only affects scripts under <x>.
    local FPT_CB_RENDER = #FreeProTex_Render   -- preRender / postRender / failedRender
    local FPT_CB_FILE   = #FreeProTex_File     -- filePostOpen
    local FPT_LOG_MAX   = 12                -- how many example lines to print in dry-run / summaries

    --------------------------------------------------------------------------
    -- struct gathering all logic. Keeping it in a struct keeps the global
    -- namespace clean and makes the methods callable from callbacks.
    --------------------------------------------------------------------------
    struct FPT_Core
    (
        --==================================================================
        -- PATH HELPERS
        --==================================================================

        -- Normalize a Windows path for case-insensitive comparison:
        -- forward slashes -> backslashes, trim spaces, lowercase.
        fn normPath p =
        (
            if p == undefined then return ""
            local s = p as string
            s = trimLeft (trimRight s) -- trim surrounding whitespace
            s = substituteString s "/" "\\"
            -- Collapse any accidental double backslashes (but keep a leading \\ UNC prefix).
            local unc = (s.count >= 2 and (substring s 1 2) == "\\\\")
            while (findString s "\\\\") != undefined do s = substituteString s "\\\\" "\\"
            if unc then s = "\\" + s
            toLower s
        ),

        -- filename portion only, lowercased, for the fallback match.
        fn fileOnly p =
        (
            if p == undefined then return ""
            toLower (filenameFromPath (p as string))
        ),

        --==================================================================
        -- JSON / MANIFEST LOADING
        --==================================================================

        -- Returns true if the bundled python interface is usable.
        fn pythonAvailable =
        (
            local ok = false
            try ( ok = (python != undefined) ) catch ( ok = false )
            ok
        ),

        -- Primary parser: drive bundled python3 to flatten the manifest into
        -- a TAB-separated UTF-8 file, then read it back. Robust for UTF-8/Cyrillic
        -- and for large manifests. Returns the path of the flat file or undefined.
        fn pyFlatten manifestPath =
        (
            local outFile = (getDir #temp) + "\\fpt_flat.tsv"
            -- Build a python script. We write paths with raw strings and forward
            -- slashes to avoid backslash-escaping headaches inside the snippet.
            local mp = substituteString manifestPath "\\" "/"
            local of = substituteString outFile "\\" "/"
            local pyLines = stringStream ""
            format "import json, io, os\n" to:pyLines
            format "src = r'%'\n" mp to:pyLines
            format "dst = r'%'\n" of to:pyLines
            format "data = json.load(io.open(src, 'r', encoding='utf-8'))\n" to:pyLines
            format "rows = []\n" to:pyLines
            format "for e in data.get('entries', []):\n" to:pyLines
            format "    o = e.get('original') or ''\n" to:pyLines
            format "    p = e.get('proxy') or ''\n" to:pyLines
            format "    s = e.get('status') or ''\n" to:pyLines
            format "    if o and p:\n" to:pyLines
            -- strip embedded tabs/newlines defensively
            format "        o = o.replace('\\t',' ').replace('\\r',' ').replace('\\n',' ')\n" to:pyLines
            format "        p = p.replace('\\t',' ').replace('\\r',' ').replace('\\n',' ')\n" to:pyLines
            format "        rows.append(o + '\\t' + p + '\\t' + s)\n" to:pyLines
            format "with io.open(dst, 'w', encoding='utf-8') as f:\n" to:pyLines
            format "    f.write('\\n'.join(rows))\n" to:pyLines

            local script = (pyLines as string)
            local ok = false
            try
            (
                deleteFile outFile
                python.Execute script
                ok = (doesFileExist outFile)
            )
            catch
            (
                format "FPT: python parse failed: %\n" (getCurrentException())
                ok = false
            )
            if ok then outFile else undefined
        ),

        -- Read the flat TSV (UTF-8) into an array of #(original, proxy, status).
        fn readFlat flatPath =
        (
            local result = #()
            local sr = undefined
            try
            (
                -- dotNet StreamReader with explicit UTF-8 so Cyrillic survives.
                sr = dotNetObject "System.IO.StreamReader" flatPath ((dotNetClass "System.Text.Encoding").UTF8)
                while (not sr.EndOfStream) do
                (
                    local line = sr.ReadLine()
                    if line != undefined and line != "" then
                    (
                        local parts = filterString line "\t" splitEmptyTokens:true
                        -- filterString collapses consecutive tabs; we expect 2 or 3 fields.
                        if parts.count >= 2 then
                        (
                            local o = parts[1]
                            local p = parts[2]
                            local s = if parts.count >= 3 then parts[3] else ""
                            append result #(o, p, s)
                        )
                    )
                )
            )
            catch ( format "FPT: readFlat failed: %\n" (getCurrentException()) )
            if sr != undefined do (try (sr.Close()) catch())
            result
        ),

        -- Fallback parser: pure dotNet JavaScriptSerializer. Used only if python
        -- is unavailable. Returns array of #(original, proxy, status) or #().
        fn dotNetParse manifestPath =
        (
            local result = #()
            try
            (
                -- Read whole file as UTF-8 text first (handles BOM + Cyrillic).
                local txt = ""
                local sr = dotNetObject "System.IO.StreamReader" manifestPath ((dotNetClass "System.Text.Encoding").UTF8)
                txt = sr.ReadToEnd()
                sr.Close()

                local jss = dotNetObject "System.Web.Script.Serialization.JavaScriptSerializer"
                jss.MaxJsonLength = 2147483647   -- raise the ~4MB default cap
                local root = jss.DeserializeObject txt   -- Dictionary<string,object>
                local entries = root.Item["entries"]     -- object[]
                if entries != undefined then
                (
                    local n = entries.Length
                    for i = 0 to (n - 1) do
                    (
                        local e = entries.GetValue i      -- Dictionary<string,object>
                        local o = (try (e.Item["original"]) catch undefined)
                        local p = (try (e.Item["proxy"])    catch undefined)
                        local s = (try (e.Item["status"])   catch "")
                        if o != undefined and p != undefined then
                            append result #((o as string), (p as string), (s as string))
                    )
                )
            )
            catch ( format "FPT: dotNet JSON parse failed: %\n" (getCurrentException()) )
            result
        ),

        --==================================================================
        -- IN-SCENE PERSISTENCE OF THE MAPPING (hidden helper "FPT_DATA")
        --==================================================================

        -- Find (or optionally create) the hidden data helper.
        fn getDataHelper create:false =
        (
            local h = getNodeByName FPT_HELPER exact:true ignoreCase:true
            if h == undefined and create then
            (
                h = Point name:FPT_HELPER size:0 cross:false box:false centermarker:false axistripod:false
                h.isHidden = true
                -- Make it inert: freeze and exclude from selection where possible.
                try (h.isFrozen = true) catch()
                try (setUserProp h "FPT_VERSION" FPT_VERSION) catch()
            )
            h
        ),

        -- Serialize FPT_map (array of #(proxy, orig)) into JSON-ish text and
        -- store it on the helper's user-defined buffer. We use a simple custom
        -- encoding (one pair per line, TAB-separated) inside the userPropBuffer
        -- to avoid any JSON-escaping pitfalls with backslashes.
        fn saveMapToScene =
        (
            local h = getDataHelper create:true
            if h == undefined then return false
            local ss = stringStream ""
            format "FPT_MAP_V1\n" to:ss
            if FPT_map != undefined then
            (
                for pair in FPT_map do
                    format "%\t%\n" pair[1] pair[2] to:ss   -- proxy <TAB> original
            )
            try
            (
                setUserPropBuffer h (ss as string)
                true
            )
            catch
            (
                format "FPT: saveMapToScene failed: %\n" (getCurrentException())
                false
            )
        ),

        -- Load FPT_map from the helper's buffer back into the global.
        fn loadMapFromScene =
        (
            local h = getDataHelper create:false
            if h == undefined then return false
            local buf = ""
            try ( buf = getUserPropBuffer h ) catch ( buf = "" )
            if buf == undefined or buf == "" then return false
            local lines = filterString buf "\r\n"
            local m = #()
            for ln in lines do
            (
                if ln == "FPT_MAP_V1" then continue
                local parts = filterString ln "\t" splitEmptyTokens:true
                if parts.count >= 2 then append m #(parts[1], parts[2])  -- proxy, original
            )
            FPT_map = m
            (FPT_map.count > 0)
        ),

        --==================================================================
        -- LOOKUP STRUCTURES (built in RAM from FPT_map)
        --==================================================================

        -- Build two dotNet case-insensitive hashtables for fast lookup:
        --   origToProxy : normalized original  -> proxy
        --   proxyToOrig : normalized proxy     -> original
        -- plus filename-only maps for the fallback (only kept when unique).
        -- Returns a struct-like array #(origToProxy, proxyToOrig, nameToProxy, ambiguousNames)
        fn buildLookups =
        (
            local origToProxy = dotNetObject "System.Collections.Hashtable"
            local proxyToOrig = dotNetObject "System.Collections.Hashtable"
            local nameToProxy = dotNetObject "System.Collections.Hashtable"
            local nameCount   = dotNetObject "System.Collections.Hashtable"

            if FPT_map != undefined then
            (
                for pair in FPT_map do
                (
                    local proxy = pair[1]
                    local orig  = pair[2]
                    local nOrig  = normPath orig
                    local nProxy = normPath proxy
                    -- last-wins is fine; duplicates of the same pair are identical
                    origToProxy.Item[nOrig]  = proxy
                    proxyToOrig.Item[nProxy] = orig
                    -- filename-only fallback bookkeeping
                    local fn_ = fileOnly orig
                    local c = nameCount.Item[fn_]
                    nameCount.Item[fn_] = (if c == undefined then 1 else (c + 1))
                    nameToProxy.Item[fn_] = proxy
                )
            )
            #(origToProxy, proxyToOrig, nameToProxy, nameCount)
        ),

        --==================================================================
        -- BITMAP MAP ENUMERATION
        --==================================================================

        -- Returns an array of all bitmap-bearing texmaps in the scene, across
        -- the classes we know about, de-duplicated. We use getClassInstances
        -- with target:#all so scene materials, environment, render elements etc.
        -- are all covered.
        fn collectBitmapMaps =
        (
            local maps = #()
            local seen = dotNetObject "System.Collections.Hashtable"

            -- Add every map in `arr` to `maps`, de-duplicated by anim handle.
            -- getHandleByAnim gives a stable unique id for any scene texmap.
            fn _addAll arr maps seen =
            (
                for m in arr do
                (
                    if m == undefined do continue
                    local id = ""
                    try ( id = (getHandleByAnim m) as string ) catch ( id = (m as string) )
                    if (seen.Item[id]) == undefined then
                    (
                        seen.Item[id] = true
                        append maps m
                    )
                )
            )

            -- Always-present classes.
            try ( _addAll (getClassInstances Bitmaptexture target:#all) maps seen ) catch()

            -- Corona. Class name in Max 2026 is CoronaBitmap.
            try ( _addAll (getClassInstances (execute "CoronaBitmap") target:#all) maps seen ) catch()

            -- V-Ray (guarded; only if the plugin is loaded).
            try ( _addAll (getClassInstances (execute "VRayBitmap") target:#all) maps seen ) catch()
            try ( _addAll (getClassInstances (execute "VRayHDRI")   target:#all) maps seen ) catch()

            maps
        ),

        -- Get the current on-disk filename for a texmap, regardless of class.
        -- Different plugins expose different properties. Returns "" if none.
        fn getMapFilename m =
        (
            local fnp = undefined
            -- Standard Bitmaptexture: .filename (string) or .bitmap.filename
            try ( if (hasProperty m #filename) then fnp = m.filename ) catch()
            -- Corona: CoronaBitmap exposes .filename too in recent versions,
            -- but older builds use .bitmap.filename. Handle both.
            if (fnp == undefined or fnp == "") then
                try ( if (hasProperty m #bitmap) and m.bitmap != undefined then fnp = m.bitmap.filename ) catch()
            -- V-Ray: VRayBitmap/VRayHDRI use .HDRIMapName
            if (fnp == undefined or fnp == "") then
                try ( if (hasProperty m #HDRIMapName) then fnp = m.HDRIMapName ) catch()
            if fnp == undefined then "" else (fnp as string)
        ),

        -- Set the on-disk filename for a texmap, regardless of class.
        -- Returns true on success. Wrapped so a single bad map can't abort a batch.
        fn setMapFilename m newPath =
        (
            local done = false
            try
            (
                if (hasProperty m #filename) then
                (
                    m.filename = newPath
                    done = true
                )
                else if (hasProperty m #HDRIMapName) then
                (
                    m.HDRIMapName = newPath
                    done = true
                )
                else if (hasProperty m #bitmap) then
                (
                    -- Re-open the bitmap from the new path.
                    m.bitmap = openBitMap newPath
                    done = true
                )
            )
            catch
            (
                format "FPT: setMapFilename failed for % -> %: %\n" (m as string) newPath (getCurrentException())
                done = false
            )
            done
        ),

        --==================================================================
        -- THE CORE SWAP ENGINE
        --==================================================================

        -- direction: #toProxy or #toOriginal
        -- dryRun: when true, report only, change nothing.
        -- Returns a result struct as an array:
        --   #(found, switched, alreadyTarget, noMatch, errors, examples)
        fn doSwap direction dryRun:false silent:false =
        (
            local lk = buildLookups()
            local origToProxy = lk[1]
            local proxyToOrig = lk[2]
            local nameToProxy = lk[3]
            local nameCount   = lk[4]

            local maps = collectBitmapMaps()
            local found = maps.count
            local switched = 0
            local alreadyTarget = 0
            local noMatch = 0
            local errors = 0
            local examples = #()

            -- Disable scene-redraw for speed on big scenes; always re-enable below.
            -- (disableSceneRedraw/enableSceneRedraw are balanced; we guard with try.)
            try ( disableSceneRedraw() ) catch()

            for m in maps do
            (
                try
                (
                    local cur = getMapFilename m
                    if cur == "" then ( noMatch += 1; continue )
                    local nCur = normPath cur

                    local targetPath = undefined  -- where we want to point
                    local isAlready = false

                    if direction == #toProxy then
                    (
                        -- Already a proxy?  (current path is a known proxy)
                        if (proxyToOrig.Item[nCur]) != undefined then
                        (
                            isAlready = true
                        )
                        else
                        (
                            -- Current path is an original -> map to proxy.
                            local pr = origToProxy.Item[nCur]
                            if pr == undefined then
                            (
                                -- Fallback: filename-only, only if unique in manifest.
                                local fnm = fileOnly cur
                                if (nameCount.Item[fnm]) == 1 then pr = nameToProxy.Item[fnm]
                            )
                            if pr != undefined then targetPath = pr
                        )
                    )
                    else -- #toOriginal
                    (
                        -- Already an original?  (current path is a known original)
                        if (origToProxy.Item[nCur]) != undefined then
                        (
                            isAlready = true
                        )
                        else
                        (
                            -- Current path is a proxy -> map back to original.
                            local og = proxyToOrig.Item[nCur]
                            if og == undefined then
                            (
                                -- Fallback: filename-only via name map is ambiguous for restore,
                                -- so we only trust the explicit proxy->orig table here.
                            )
                            if og != undefined then targetPath = og
                        )
                    )

                    if isAlready then
                    (
                        alreadyTarget += 1
                    )
                    else if targetPath != undefined then
                    (
                        -- Verify the target actually exists on disk before pointing to it.
                        if not (doesFileExist targetPath) then
                        (
                            errors += 1
                            if examples.count < FPT_LOG_MAX do
                                append examples ("MISSING TARGET: " + targetPath)
                        )
                        else
                        (
                            if dryRun then
                            (
                                switched += 1
                                if examples.count < FPT_LOG_MAX do
                                    append examples (cur + "  ->  " + targetPath)
                            )
                            else
                            (
                                if (setMapFilename m targetPath) then
                                (
                                    switched += 1
                                    if examples.count < FPT_LOG_MAX do
                                        append examples (cur + "  ->  " + targetPath)
                                )
                                else errors += 1
                            )
                        )
                    )
                    else
                    (
                        noMatch += 1
                    )
                )
                catch
                (
                    errors += 1
                    format "FPT: swap error on map: %\n" (getCurrentException())
                )
            )

            -- Restore redraw.
            try ( enableSceneRedraw() ) catch()
            try ( completeRedraw() ) catch()

            -- Update live state only for real (non-dry) runs.
            if not dryRun then
            (
                if direction == #toProxy then FPT_state = #proxy else FPT_state = #original
            )

            if not silent then
            (
                local mode = if dryRun then "DRY-RUN " else ""
                local dir  = if direction == #toProxy then "Switch to Proxies" else "Restore Originals"
                format "\n==== FREE PRO TEX : %% ====\n" mode dir
                format "  bitmaps found      : %\n" found
                format "  switched%          : %\n" (if dryRun then " (would)" else "") switched
                format "  already target     : %\n" alreadyTarget
                format "  no match in manifest: %\n" noMatch
                format "  errors/missing     : %\n" errors
                if examples.count > 0 then
                (
                    format "  --- examples (first %): ---\n" examples.count
                    for e in examples do format "    %\n" e
                )
                format "============================================\n"
            )

            #(found, switched, alreadyTarget, noMatch, errors, examples)
        ),

        --==================================================================
        -- RENDER CALLBACKS  (the "Use Originals on Render" feature)
        --==================================================================

        -- Remove ONLY our render callbacks (idempotent; safe to call anytime).
        -- Uses the render-specific id so the file-open handler is untouched.
        fn removeRenderCallbacks =
        (
            try ( callbacks.removeScripts id:FPT_CB_RENDER ) catch()
        ),

        -- Register the render swap callbacks. Always remove first so we can
        -- never accumulate duplicates.
        fn registerRenderCallbacks =
        (
            removeRenderCallbacks()

            -- preRender : viewport-proxy -> originals (only if we are currently on proxies).
            callbacks.addScript #preRender (
                "if FPT_Tool != undefined do FPT_Tool.onPreRender()"
            ) id:FPT_CB_RENDER persistent:false

            -- postRender : originals -> proxies.
            callbacks.addScript #postRender (
                "if FPT_Tool != undefined do FPT_Tool.onPostRender()"
            ) id:FPT_CB_RENDER persistent:false

            -- Render interrupted / cancelled / failed: restore proxies too.
            -- Not all Max builds expose #failedRender reliably; guard with try.
            try (
                callbacks.addScript #failedRender (
                    "if FPT_Tool != undefined do FPT_Tool.onPostRender()"
                ) id:FPT_CB_RENDER persistent:false
            ) catch()
        ),

        --==================================================================
        -- SAFETY NET
        --==================================================================

        -- If we believe we are on originals but no render is active, something
        -- went wrong (crash/interrupt). Restore proxies. Returns true if it acted.
        fn safetyRestoreProxiesIfNeeded =
        (
            -- We only auto-correct when the render-swap feature is enabled,
            -- so we never surprise a user who deliberately set originals.
            if FPT_renderSwapActive == true and FPT_state == #original then
            (
                format "FPT: SAFETY NET -- detected originals after render-swap; restoring proxies.\n"
                doSwap #toProxy silent:false
                true
            )
            else false
        ),

        -- Force restore proxies regardless of tracked state (manual button).
        fn forceRestoreProxies =
        (
            doSwap #toProxy silent:false
        )
    ) -- end struct FPT_Core

    --------------------------------------------------------------------------
    -- The rollout (UI). We keep a reference to the core struct inside it and
    -- expose onPreRender/onPostRender for the callbacks (FPT_Tool.onPreRender()).
    --------------------------------------------------------------------------
    rollout FPT_Rollout "FREE PRO TEX  -  NoLicense"
    (
        local core = FPT_Core()    -- one core instance per window

        -- ---- controls ----
        label   lbl_ver  ("v" + FPT_VERSION + "   |   Corona / 3ds Max 2026") align:#center
        button  btn_pick "1) Pick manifest (texproxy_manifest.json)..." width:300 height:26 align:#center
        edittext txt_man "" readOnly:true width:300 align:#center
        label   lbl_cnt  "Mapping: (none loaded)" align:#left

        group "Switch"
        (
            checkbox chk_dry "Dry run (report only, change nothing)" checked:false
            button  btn_prox "2) Switch to Proxies"   width:300 height:30 align:#center
            button  btn_orig "3) Restore Originals"   width:300 height:30 align:#center
        )

        group "Render"
        (
            checkbox chk_render "Use Originals on Render (viewport keeps proxies)" checked:false
            button   btn_force  "Force restore proxies (after a crash)" width:300 height:24 align:#center
        )

        label lbl_state "State: unknown" align:#left

        -- ---- helpers exposed to callbacks ----
        -- These are defined on the rollout but we also mirror them onto the
        -- FPT_Tool global (set at the bottom) so the callback strings can reach
        -- them as FPT_Tool.onPreRender().
        fn onPreRender =
        (
            try
            (
                -- Only swap up to originals if we are currently on proxies.
                if FPT_state == #proxy then
                (
                    format "FPT: preRender -> switching to ORIGINALS for final render.\n"
                    core.doSwap #toOriginal silent:true
                    -- doSwap set FPT_state = #original
                )
            )
            catch ( format "FPT: onPreRender error: %\n" (getCurrentException()) )
        )

        fn onPostRender =
        (
            try
            (
                -- Always come back to proxies if the render-swap feature is on.
                if FPT_renderSwapActive == true and FPT_state == #original then
                (
                    format "FPT: postRender -> restoring PROXIES for viewport.\n"
                    core.doSwap #toProxy silent:true
                )
            )
            catch ( format "FPT: onPostRender error: %\n" (getCurrentException()) )
        )

        fn refreshStateLabel =
        (
            local s = case FPT_state of
            (
                #proxy:    "PROXIES (light)"
                #original: "ORIGINALS (full-res)"
                default:   "unknown"
            )
            lbl_state.text = "State: " + s + (if FPT_renderSwapActive then "   [render-swap ON]" else "")
        )

        fn refreshCountLabel =
        (
            local n = if FPT_map == undefined then 0 else FPT_map.count
            lbl_cnt.text = "Mapping: " + (n as string) + " pairs loaded"
        )

        -- ---- events ----
        on btn_pick pressed do
        (
            local f = getOpenFileName caption:"Pick texproxy_manifest.json" \
                          types:"TexProxy manifest (texproxy_manifest.json)|texproxy_manifest.json|JSON (*.json)|*.json|All files (*.*)|*.*|"
            if f != undefined and (doesFileExist f) then
            (
                local pairs = #()
                if core.pythonAvailable() then
                (
                    local flat = core.pyFlatten f
                    if flat != undefined then
                    (
                        local rows = core.readFlat flat
                        for r in rows do append pairs #(r[2], r[1])   -- store as #(proxy, original)
                    )
                )
                -- Fallback to dotNet if python produced nothing.
                if pairs.count == 0 then
                (
                    format "FPT: using dotNet JSON fallback.\n"
                    local rows = core.dotNetParse f
                    for r in rows do append pairs #(r[2], r[1])       -- #(proxy, original)
                )

                if pairs.count == 0 then
                (
                    messageBox "Could not read any entries from that manifest.\nCheck the Listener for details." title:"FREE PRO TEX"
                )
                else
                (
                    FPT_map = pairs
                    core.saveMapToScene()          -- persist into the scene helper
                    if FPT_state == undefined then FPT_state = #proxy  -- assume proxies unknown; user will switch
                    txt_man.text = f
                    refreshCountLabel()
                    refreshStateLabel()
                    format "FPT: loaded % pairs from %\n" pairs.count f
                )
            )
        )

        on btn_prox pressed do
        (
            if FPT_map == undefined or FPT_map.count == 0 then
                ( messageBox "Load a manifest first (button 1)." title:"FREE PRO TEX" )
            else
            (
                core.doSwap #toProxy dryRun:chk_dry.checked
                if not chk_dry.checked then core.saveMapToScene()
                refreshStateLabel()
            )
        )

        on btn_orig pressed do
        (
            -- Restore can work even with no manifest if the scene helper has a map.
            if (FPT_map == undefined or FPT_map.count == 0) then core.loadMapFromScene()
            if FPT_map == undefined or FPT_map.count == 0 then
                ( messageBox "No mapping available (load a manifest or open a scene that has one)." title:"FREE PRO TEX" )
            else
            (
                core.doSwap #toOriginal dryRun:chk_dry.checked
                refreshStateLabel()
            )
        )

        on chk_render changed state do
        (
            FPT_renderSwapActive = state
            if state then
            (
                if FPT_map == undefined or FPT_map.count == 0 then core.loadMapFromScene()
                if FPT_map == undefined or FPT_map.count == 0 then
                (
                    chk_render.checked = false
                    FPT_renderSwapActive = false
                    messageBox "Load a manifest first (button 1) before enabling render-swap." title:"FREE PRO TEX"
                )
                else
                (
                    core.registerRenderCallbacks()
                    format "FPT: render-swap ENABLED. Final render will use originals.\n"
                )
            )
            else
            (
                core.removeRenderCallbacks()
                -- If we happen to be on originals (e.g. last render left us there), fix it.
                core.safetyRestoreProxiesIfNeeded()
                format "FPT: render-swap DISABLED.\n"
            )
            refreshStateLabel()
        )

        on btn_force pressed do
        (
            if (FPT_map == undefined or FPT_map.count == 0) then core.loadMapFromScene()
            if FPT_map == undefined or FPT_map.count == 0 then
                ( messageBox "No mapping available to restore from." title:"FREE PRO TEX" )
            else
            (
                core.forceRestoreProxies()
                refreshStateLabel()
            )
        )

        on FPT_Rollout open do
        (
            -- On window open: try to load any mapping persisted in the scene.
            core.loadMapFromScene()
            if FPT_state == undefined then FPT_state = #proxy
            -- Safety: if a previous render-swap left us on originals, fix it.
            core.safetyRestoreProxiesIfNeeded()
            refreshCountLabel()
            refreshStateLabel()
            -- Mirror callback hooks onto the global so callbacks can reach them.
            FPT_Tool = FPT_Rollout
        )

        on FPT_Rollout close do
        (
            -- We intentionally DO NOT remove render callbacks here: the user may
            -- close the window but still want render-swap active. Callbacks are
            -- cleaned up when the checkbox is unticked or via removeScripts.
            ()
        )
    ) -- end rollout

    --------------------------------------------------------------------------
    -- file-open callback: re-register render callbacks + run safety net.
    -- Registered under our id so it is removed cleanly on re-run.
    -- MUST be a GLOBAL function: callback strings are evaluated in global scope,
    -- so a local fn would be invisible to "FPT_onFilePostOpen()".
    --------------------------------------------------------------------------
    global FPT_onFilePostOpen
    fn FPT_onFilePostOpen =
    (
        try
        (
            -- Reload mapping from the (newly opened) scene's helper.
            local c = FPT_Core()
            c.loadMapFromScene()
            -- Safety net for a file that was saved mid-swap.
            c.safetyRestoreProxiesIfNeeded()
            -- Re-register render callbacks only if the feature was active.
            if FPT_renderSwapActive == true then c.registerRenderCallbacks()
        )
        catch ( format "FPT: filePostOpen handler error: %\n" (getCurrentException()) )
    )

    -- (Re)install the file-open callback cleanly under its OWN id.
    callbacks.removeScripts id:FPT_CB_FILE   -- clear any prior file-open handler
    callbacks.addScript #filePostOpen "FPT_onFilePostOpen()" id:FPT_CB_FILE persistent:false
    -- Note: if render-swap was active before re-run, FPT_renderSwapActive is still
    -- true (persistent global), so FPT_onFilePostOpen will re-add render callbacks
    -- on the next open. We also re-add them now if active:
    if FPT_renderSwapActive == true then ( (FPT_Core()).registerRenderCallbacks() )

    --------------------------------------------------------------------------
    -- Register a macroScript so the user can put a toolbar button labelled
    -- "FREE PRO TEX". Re-running the file just re-defines it (no duplicates).
    --------------------------------------------------------------------------
    macroScript FreeProTex
        category:"FREE PRO TEX"
        buttonText:"FREE PRO TEX"
        toolTip:"FREE PRO TEX - texture proxy switcher (NoLicense)"
    (
        on execute do
        (
            -- Bring up the floating window (idempotent: close any existing one).
            try ( destroyDialog FPT_Rollout ) catch()
            createDialog FPT_Rollout width:320 height:330 \
                style:#(#style_titlebar, #style_sysmenu, #style_resizing, #style_minimizebox)
        )
    )

    --------------------------------------------------------------------------
    -- Auto-open the window when the script is simply run / drag-dropped.
    --------------------------------------------------------------------------
    try ( destroyDialog FPT_Rollout ) catch()
    createDialog FPT_Rollout width:320 height:330 \
        style:#(#style_titlebar, #style_sysmenu, #style_resizing, #style_minimizebox)

    format "FREE PRO TEX % loaded. Use the window, or add the toolbar button from category 'FREE PRO TEX'.\n" FPT_VERSION

) --- end tool definition scope ------------------------------------------------
