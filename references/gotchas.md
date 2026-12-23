# Gotchas (learned the hard way on the first build, N421JW, Fenix A319 IAE SL, Dec 2026)

Each entry: **symptom → cause → fix**. Keep this file current; it is the most valuable part of the skill.

## Format and packaging

1. **The paint kit's templates are MSFS 2020 format.**
   Older Fenix paint kits ship `aircraft.cfg` + `TEXTURE.*` + DDS templates. Native MSFS 2024 Fenix uses a modular
   `SimObjects/Airplanes/FNX_32X/liveries/<creator>/<id>/livery.cfg` structure with KTX2 textures.
   **Fix:** treat an installed Fenix livery package (e.g. `fnx-aircraft-319-liveries`) as the ground truth for
   structure, texture names and file formats. Read it at runtime; never hard-code from the kit's templates.

2. **Livery shows as "High Density" (or the wrong cabin).**
   `required_tags` without a cabin tag lets the sim pick a preset.
   **Fix:** always include the cabin tag, e.g. `required_tags = "A319,IAE,SL,Cabin_A319_SD"`.
   Tags per Fenix docs: base `A319|A320|A321`, engine `CFM|IAE`, wing `WF|SL`,
   cabin `Cabin_A319_SD|Cabin_A319_HD|Cabin_A321_SingleClass|Cabin_A321_TwoClass`.

3. **KTX2 without the SDK works.** Verified in the sim.
   Fenix albedo textures are KTX2, `vkFormat 133` (BC1 RGBA UNORM), **one mip level**, no supercompression,
   320-byte header incl. DFD and `ASOBO_*` key/values. **Fix:** copy the header from a BC1 albedo KTX2 in the
   user's own install, patch width/height and the level-0 byte lengths, append BC1 blocks. Write a sidecar
   `<name>.KTX2.json` = `{"Version":2,"SourceFileDate":<FILETIME>,"Flags":["FL_BITMAP_COMPRESSION"]}`.
   Do not ship any Fenix/Asobo file bytes in this repo.

4. **Texture names (A319 SL, IAE):** `A319_FUSE_1/2/3_ALBD`, `A320_TAIL_ALBD`, `A320_IAE_COWLING_ALBD`,
   `A320_SHARKLETS_ALBD`, `A320_STABS_ALBEDO` (note *ALBEDO*), each `.PNG.KTX2`. Anything omitted falls back to
   Fenix defaults (wing, decals, cabin). A320/A321 names: read from an installed livery of that type.

5. **`layout.json` must match the files on disk.** Regenerate it (paths, sizes, FILETIME dates) and
   `manifest.json` `total_package_size` after *every* file change, on the target machine.

6. **Community folder location varies.** MS Store: `%LOCALAPPDATA%\Packages\Microsoft.Limitless_8wekyb3d8bbwe\LocalCache\Packages\Community`.
   Steam/custom: read `InstalledPackagesPath` from `UserCfg.opt`. Fenix installs as `fnx-aircraft-319-321`,
   `fnx-aircraft-320`, `fnx-aircraft-a32x-common` and `*-liveries`. Variant presets live under
   `fnx-aircraft-319-321/SimObjects/Airplanes/FNX_32X/presets/fnx/` (e.g. `FNX_319_IAE_SL_SD`).

## The paint kit

7. **The main kit is a 5–10 GB PSB.** `psd-tools` loads everything into RAM and cannot open it.
   **Fix:** `psb_overlay.py` parses only the layer records (instant; `--list` prints every layer's group path)
   and decodes pixel data row by row on demand. The A319/A320 canvas is 24576×8192 = `FUSE_1 | FUSE_2 | FUSE_3`
   side by side; the A321 adds `FUSE_4`.

8. **Affine overlay trick.** Every blend in the kit (normal, multiply, screen, isolated groups, clipping, masks)
   is affine in the base paint, so `final = paint * M + A`. Composite once with the base layer black (→ A) and
   once white (→ M + A); then any design is a cheap multiply-add. Overlay/soft-light layers are only
   approximately affine; they are small. Adjustment layers (Curves) are skipped.

9. **Bare metal shows through on dark liveries.** Fine on white, ugly on navy: elevator plates, door brackets,
   trim plates, metal panels, the bulk-cargo door frame, APU metal and dirt, door buffers, spoiler streaks
   that land on the aft crown. **Fix:** `[kit] hide_bare_metal = true` hides the per-kit lists in
   `variants.BARE_METAL` (group paths; all three validated in the sim). For anything else, find the layer
   behind a bad pixel with `scripts/psb_probe.py KIT.psb X,Y` or `scripts/kit_layer_stats.py KIT.psb x0 y0 x1 y1`
   and hide it with `[kit] hide = ["KITFILE:group/path/layer"]`.

10. **Kit FBX UVs match the PSB canvas.** Verified by overlaying window cut-outs. Use the FBX to paint in 3D.

## Painting in 3D

11. **Paint by 3D position, not by UV.** Rasterise each mesh into UV space to get a per-texel (x, y, z) map,
    evaluate the design in aircraft metres, dilate ~24 px past island edges to hide seams.
    Kit FBX axes: y = longitudinal (nose ≈ −11.85 m, tail ≈ +22.1 m on the A319), z up, **+x = port (left)**.

12. **Registration text is mirrored on one side.** Port side reads nose→tail (+y), starboard reads tail→nose.
    Check both sides in a preview before building.

13. **Registration is not dynamic.** `atc_id` drives ATC and the cockpit plate only; the exterior reg is painted.
    Place it between the aft door and the horizontal stabiliser. **The kit has no stabiliser mesh**, so previews
    can't show the overlap; on the A319 a centre of y≈15.55 m, z≈1.95 m, cap height 0.36 m clears both.

14. **White wedge at the fin root.** If the colour sweep reaches the crown aft of the fin leading edge, a white
    sliver runs up the dorsal fillet. **Fix:** end the sweep curve at the crown by ~y 16 m on the A319 and paint
    TAIL-mesh texels above the fillet height (z > 2.9 m, y > 13.5 m) in the fin colour.

15. **The public FBX contains option geometry** (e.g. cargo-door variants) that the sim hides. Patches that look
    wrong in Blender may not exist in the sim and vice versa: always confirm in the sim.

## Thumbnails

16. **Blender renders of the kit FBX make poor thumbnails**: no wing, gear, flaps or stabiliser mesh.
    **Fix:** use the sim's Developer Mode → Tools → **Aircraft Capture Tool**. Spawn the exact livery, load a
    preset (`templates/thumbnail_preset.xml` or Microsoft's), choose an output folder, Capture.
    Sizes: `thumbnail.png` 720×344 opaque, `thumbnail_button.png` 830×260 with alpha,
    `thumbnail_side.png` 930×340 with alpha. A new (empty) DevMode project is needed to unlock the menu; choose
    Cancel at the "Publishing Item selection" prompt. There is **no camera named "Side"**; set a side-on custom
    camera for a true profile.

## Machine / tooling

17. **Memory:** an 8K texture build peaks at ~5 GB. Build textures one at a time; never alongside a render.
18. **Windows + WSL/VM mounts:** memory-mapped writes to a Windows-mounted folder occasionally die with
    "Bus error"; re-run the failed row range (the overlay builder works in resumable row chunks).
19. **Validation loop:** decode the written KTX2 back (texture2ddecoder) and compare to the preview PNG before
    installing; mean abs diff should be ≲ 2/255.
20. **Registration edges differ between machines.** Rebuilding N421JW on Windows (Pillow 13 / FreeType 2.14) gave
    byte-identical textures except ~11k texels of FUSE_3 (0.01 %), all on registration glyph edges: FreeType
    versions anti-alias glyphs differently. **Fix:** not a bug. The regression test judges by mean diff and
    % of texels > 8/255, not byte equality; `fonts/` pins the typeface but not the rasteriser.

## Kit compositing (found adding A320 / A321)

21. **Pass-through groups at reduced opacity.** The A320 kit's `Weathering/V2 Dirt/Aero Main` is a
    pass-through group at opacity 161; the IAE cowling (`Weathering`, 128) and sharklet (`Albedo 4096/Weathering`,
    191) kits have the same pattern. Compositing such a group *in isolation* turns its multiply layers into a
    light veil: on navy the A320 fuselage came out as grey "granite" noise.
    **Fix (in `psb_overlay.py`):** blend the children straight onto the backdrop, then fade the result towards the
    backdrop by the group opacity. N421JW was built before this fix: its IAE cowling and sharklet textures carry a
    faint veil and change slightly on a rebuild (regression baseline: expect differences on those two only).
22. **The three main kits are organised differently.** Layer names, groups and even the base layer differ
    (A319: `Base` at the root; A320: `Livery/Base`; A321: `albedo 8192/Livery/Base`), and the A321 kit has two
    layers called `Base`. Never address kit layers by index: use group paths (`psb_overlay.py --list` prints
    them), with `Name#index` only to pin a duplicated path. All kit knowledge lives in `scripts/variants.py`.
23. **The A320 kit merges every bare-metal detail into one `Details` layer**, so "hide bare metal" on an A320
    hides all of it (door brackets, panels, APU metal). Checked in the sim on the navy N320JW test livery. The A321
    list is per-layer like the A319's; checked on the N321JW test livery.
24. **Kit FBX object names differ in case** (A320: `Fuse_1`, `Tail`). `mesh_export.py` normalises them.
25. **Fuselage lengths differ only by plugs fore and aft of the wing.** Nose, tail section, fin and wing are
    identical across A319/A320/A321, offset in y. `[aircraft] designed_for` retargets a design between types
    (piecewise mapping in `variants.retarget_y`); registration text is moved, never stretched. Fuselage *tiles* do
    not line up between types (the A321 has four), so a retargeted design paints every fuselage tile of the target
    type; in a spec, `parts = ["FUSE"]` means the same thing on any type.
26. **On the A321, the flap texture shares `FUSE_4` with the tail-cone panels.** The kit's top-level `Flaps`
    group has an opaque base fill over the whole tile, so its overlay has M = 0 on the tail-cone islands and the
    livery never shows there (bare grey tail cone). Hiding `Flaps` outright loses the flap detail instead.
    `overlay.py` composites the tile twice (`Texture.mesh_hide`) and `build_textures.py` uses the `_mesh`
    overlay under the fuselage mesh and the normal one elsewhere.
27. **A dark line around the wing-to-body fairing is part of Fenix's model, not the livery.** In low sun at close
    range a black seal/gap line traces the fairing edge on both sides. The public FBX has no wing or fairing seal
    and the albedo there matches Fenix's own house and Delta A321 textures; the house liveries show the same line.
    Nothing a livery can change, so don't chase it.
28. **Only the fuselage and tail are retargeted.** Engines, sharklets and wingtip fences sit at identical
    coordinates in every type's kit FBX (they hang off the wing, which doesn't move). Running them through
    `retarget_y` shifted the IAE lip band about 25 cm aft on the A321; `Spec.paint` now retargets FUSE_* and TAIL only.

## Design input (photos, logos)

29. **Calibrate photos on the nose and the fin tip, not the tail cone.** The tail cone is blunt and its
    vertical position is easy to misjudge by several pixels; with `nose` + `tail` the mapping tilted and a
    traced curve came out 25-33 cm low along the fuselage. `nose` + `fin_top_le` on the same eyeballed render
    gave curves within 7 cm. `photo_calibrate.py` warns when `fin_top_le` is missing. Fit an affine, not a
    homography: airliner landmarks are nearly collinear and a 4-point homography from them is wildly unstable.
30. **Decals are projected in the side view.** `image` and `text` layers map (y, z) to the picture, so on a
    curved surface they would smear where the surface turns away from the side: the fin's leading edge, the
    rudder hinge gap, the trailing edge, the crown and belly. Image decals fade out by surface normal there
    (|normal.x| 0.6 -> 0.3) unless the layer sets `wrap = true`; an `abs_x` clip doesn't work for this (the
    fin is only ~0.2 m thick, so the edges and the sides overlap in x). Text has no fade: keep titles and
    registrations on the fuselage sides with `where = { abs_x_gt = 0.8 }`. Starboard is `readable` by
    default (same picture as port); a directional mark that must face the nose on both sides wants
    `starboard = "mirror"`.
