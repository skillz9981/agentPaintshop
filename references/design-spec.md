# Design spec format (`spec_version = 1`)

A design spec is a TOML file in `specs/` that fully describes a livery's paint. It holds no code, and
`scripts/livery_spec.py` paints it. Workflow step 2 turns a brief (prompt / logo / photos) into one of these;
everything after that (`build_textures.py --spec ...`) is mechanical.

`specs/n421jw.toml` is the worked example and the regression spec: it must keep reproducing the installed
N421JW package (`tests/test_spec_equivalence.py`, `tests/regress_n421jw.py`).

Check a spec without building anything:

    python scripts/livery_spec.py specs/my_livery.toml

Unknown keys, undefined curves or colours, unknown parts and missing fonts all fail with a message that
names the key.

Specs are treated as untrusted input, because people share them:

- `livery.id` and `livery.creator` become folder names: letters, digits, spaces and `. _ -` only.
- Text that ends up in `livery.cfg` (`name`, `registration`, `[fnx]`, `[atc]`) is one line without double quotes.
- Image and font paths are relative and stay inside the folder they are looked up in. Absolute paths, `..` out of
  the folder and network shares are refused; copy the file next to the spec instead.

## Coordinates

Aircraft metres in the kit FBX space (gotcha 11): **y** longitudinal (A319 nose ≈ −11.85, tail ≈ +22.1),
**z** up (belly ≈ −1.0, crown ≈ 3.14), **x** lateral, **+x = port (left)**. Curves are drawn in the side view
as `[y, z]` pairs and apply to both sides.

## Top level

| key | meaning |
|---|---|
| `spec_version` | `1` |
| `[livery]` | `id`, `name` (required); `creator`, `registration` |
| `[aircraft]` | `type` (`A319`/`A320`/`A321`), `engine` (`CFM`/`IAE`), `wing` (`WF`/`SL`); `cabin` (A319: `Cabin_A319_SD`/`_HD`, A321: `Cabin_A321_SingleClass`/`_TwoClass`, A320: none; gotcha 2); `designed_for` (type the coordinates were drawn on; default = `type`, gotcha 25) |
| `[kit]` | `hide_bare_metal = true` paints over the kit's bare-metal plates (dark liveries, gotcha 9); `hide` / `show` = lists of `"KITFILE:group/path/layer"` for finer control |
| `[fnx]` | Fenix livery options written to `livery.cfg` (`fnx_selcal_code = "AB-CD"`, `fnx_weight_unit = 1`, ...; full list in `references/fenix-2024-format.md`) |
| `[atc]` | `atc_airline`, `icao_airline`, `atc_parking_types`, `atc_parking_codes`, `atc_flight_number`. `atc_id` is `livery.registration` |
| `[palette]` | `name = "#RRGGBB"`; every colour elsewhere is a palette name or a literal `#RRGGBB` |
| `[paint]` | `base` = colour every texel starts from (and unpainted texels get); `flat = { PART = colour }` for parts painted in one colour without a mesh (`STABS`: the kit has no stabiliser mesh) |
| `[curves.NAME]` | named side-view curves (below) |
| `[[layers]]` | paint layers, applied in file order (below) |

Parts: `FUSE` (every fuselage tile of the type) or `FUSE_1`…`FUSE_3` (A321: …`FUSE_4`), `TAIL`, `IAE` or `CFM`, `Sharklets` (SL), and the flat parts
`STABS` and `FENCE` (WF wingtip fence): the kit has no mesh for those, so they take one colour from
`paint.flat` (default: `paint.base`). Which parts a variant needs: `python scripts/variants.py`.

## Curves

Define a curve before you use it.

```toml
[curves.swoosh_edge]
bezier = [[-10.5, -1.45], [2.0, -0.95], [10.6, 0.60], [17.4, 3.75]]   # 3 (quadratic) or 4 (cubic) points
below = -5.0     # curve height used forward of the first point (optional, default -5 = "under the belly")
above = 50.0     # curve height used aft of the last point  (optional, default 50 = "over the fin")

[curves.accent]
offset = { curve = "swoosh_edge", distance = 0.145 }   # parallel curve, shifted up (normal direction) by metres

[curves.fin_accent]
bezier = [{ on = "accent", z = 3.14 },   # the point where curve "accent" reaches height z
          { dy = 2.4, z = 4.6 },         # y relative to the first point
          [20.55, 9.25]]
```

## Layers

```toml
[[layers]]
name   = "swoosh"                          # for messages only
parts  = ["FUSE_1", "FUSE_2", "FUSE_3", "TAIL"]
color  = "navy"
shape  = { below = "swoosh_edge" }
where  = { y_gt = 13.5, z_gt = 3.30 }      # optional hard clip: paint only where all conditions hold
unless = { z_gt = 2.55 }                   # optional hard clip: never paint where all conditions hold
```

Clip keys: `x_gt x_lt y_gt y_lt z_gt z_lt abs_x_gt abs_x_lt` (strict comparisons, metres).

Shapes (edges are anti-aliased over one texel, except text and clips):

| shape | paints |
|---|---|
| `"all"` | the whole part |
| `{ below = CURVE }` | everything under the curve |
| `{ above = AXIS, value = V }` | everything with that axis coordinate > V |
| `{ band = AXIS, center = C, half_width = W }` | a band \|axis − C\| < W (e.g. a cowling lip ring) |
| `{ stripe = CURVE, width = W }` | a stripe of width W centred on the curve (side view). Optional `near = CURVE, near_dz = D` only looks within D metres vertically of another curve (stops a stripe leaking onto unrelated geometry) |
| `{ text = "N421JW", font = "DejaVuSans-Bold.ttf", center = [y, z], height = H }` | text with bounding-box height H metres, centred at (y, z). Optional `align = "forward"` / `"aft"` puts the nose-side / tail-side end of the lettering at y instead (the same end on both sides). y may be a named station of the target type instead of a number: `"first_window"` (leading edge of the first cabin window) or `"last_window"` (trailing edge of the last); named stations are never retargeted. Reads nose→tail on the port side and tail→nose on starboard (gotcha 12); use `where = { abs_x_gt = 0.8 }` to keep it on the fuselage sides. Fonts come from the spec's folder, `fonts/`, then the system font folder |
| `{ image = "assets/logo.png", center = [y, z], height = H }` | an image decal (PNG; transparency respected), `height` **or** `width` in metres, optional `angle` (degrees, positive tilts the top toward the nose on the port side; mirrored on starboard) and `starboard = "readable"` (default: looks the same as on port) or `"mirror"` (a directional mark keeps facing the nose). Without a layer `color` the image keeps its own colours; with one, the image's alpha is painted in that colour (single-colour logos). The decal fades out where the surface turns away from the side (fin leading edge, crown); `wrap = true` paints straight through. Paths are relative to the spec, then the repo (gotcha 30) |

A layer only touches the parts it lists, so to give one part different clips, split the layer (see the two
accent-stripe layers in `n421jw.toml`).

## One design, several types

Draw the design once (say on the A319) and set `designed_for = "A319"` in the other types' specs. Stations are
remapped through the fuselage plugs (`variants.retarget_y`): nose, tail section, fin and wing keep their shape;
the cylinder in between stretches. Text keeps its size. Heights (z) are the same on all three types.

Landmarks per type (kit metres, from `variants.LANDMARKS`):

| | nose | tail | constant section | fin LE root (z 3.8) |
|---|---|---|---|---|
| A319 | −11.85 | 22.10 | −7.71 … 13.14 | 14.93 |
| A320 | −13.45 | 24.23 | −9.32 … 15.27 | 17.07 |
| A321 | −17.74 | 26.90 | −13.60 … 17.94 | 19.74 |

Wing root −1.45 … 4.90 and engines are at the same y on all three. Crown ≈ 3.14, belly ≈ −1.0.

## Placement conventions

- **Titles** (airline name) start aft of door 1, in line with the first cabin window, and never run onto the
  1L/1R door: `center = ["first_window", z], align = "forward"`. On the starboard side the text reads the
  other way, so the same setting makes it *end* at the first window, which is what airlines do.
- Titles sit above the window line (window centre z ≈ 1.69, top ≈ 1.85): z ≈ 2.2-2.4 for 0.6-0.8 m letters,
  under the crown curvature (keep the top below z ≈ 2.8).
- **Registration** goes aft, between the last window / aft door and the tailplane (gotcha 13);
  `"last_window"` with `align = "aft"` gives a starting point.
- Logos go on the fin; big tail art fades off the leading edge on its own (gotcha 30).

Cabin windows per type (`variants.WINDOWS`): first window leading edge A319 −5.82, A320 −6.90, A321 −11.71;
last window trailing edge A319 12.23, A320 14.36, A321 17.04.

## Tips for writing a spec from a brief

- Start from the closest example: `n421jw.toml` (swoosh, dark), `examples/lumen_a320.toml` (classic: belly,
  cheatline, tinted fin logo, titles), `examples/lumen_a321.toml` (bold tail section, pinstripe, full-colour
  logo, retargeted). Change the palette and curves, and preview at 2K before any 8K build.
- From a photo: `references/photo-to-spec.md` (calibrate, trace boundaries, sample colours).
- Registration: keep it between the aft door and the stabiliser (gotcha 13).
- On dark liveries, check the fin root (gotcha 14) and skip bare-metal kit layers (gotcha 9).
