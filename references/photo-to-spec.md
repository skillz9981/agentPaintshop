# From a photo to a design spec

Use this when the user wants a livery they have seen: a photo of a real aircraft, a screenshot or a render.
The output is an ordinary design spec (`references/design-spec.md`); everything after that is the normal
workflow. `scripts/photo_calibrate.py` puts the kit's coordinates on the photo so curves, heights and colours
are measured instead of guessed.

## 0. Pick the photo, then the variant

- **Side-on, level, whole aircraft in frame** works best. A 3/4 view still works for the fuselage cheatline and
  tail, with more error toward the far end. Several photos are fine: calibrate each one.
- Identify the variant from the photo and confirm it with the user: **A319/A320/A321** by length and the
  over-wing exits (A319: one pair, A320: two, A321: none, with doors fore and aft of the wing), **CFM vs IAE**
  (CFM56: short, rounded nacelle with the fan exhaust ahead of the core; V2500: long nacelle that runs to the
  core exhaust; NEO engines are not among the kit's variants, `variants.ENGINES`), **sharklets vs wingtip
  fences**.
- If the photo shows a different type than the user flies, build the spec on the photo's type and set
  `designed_for` on the user's type (gotcha 25), or just calibrate on the user's type: the nose, fin and tail
  sections are identical, so a photo of an A321 calibrated as A320 is right fore and aft of the wing.

## 1. Calibrate

```
python scripts/photo_calibrate.py photo.jpg --type A320 --list          # landmark names and kit coordinates
python scripts/photo_calibrate.py photo.jpg --type A320 --out work/photo/<id> \
    --point nose=PX,PY --point fin_top_le=PX,PY [--point tail=PX,PY ...]
```

- Read pixel positions off the photo (open it with the Read tool; give coordinates in the image's own pixels).
  **Use `nose` (radome tip) and `fin_top_le` (fin tip, leading-edge corner)**: they are sharp, far apart and
  differ in height, so they pin scale, rotation and vertical position. The blunt tail cone is easy to misread
  by several pixels vertically; in a test that tilted the whole mapping enough to move curves 30 cm
  (gotcha 29). Add `fin_top_te`, `tail`, `crown_at_fin_le`, `belly_at_wing_le` as extra points if they are
  clear. Two points fit a similarity, three or more a least-squares affine.
- Open `calib.png`: the kit's side silhouette is drawn in red, the metre grid in cyan (y) and yellow (z). Nudge
  the points until the outline sits on the fuselage, fin and tail cone. The near engine and wingtip sit off
  the fuselage's plane and won't line up in a perspective photo; ignore them.
- A starboard-side photo (nose to the right) is detected from the nose/tail order and handled.

## 2. Measure

All with `--calib work/photo/<id>/calib.json`:

| need | option | gives |
|---|---|---|
| a colour boundary (cheatline edge, belly line, tail cut) | `--boundary UPPER LOWER Y0,Y1 Z0,Z1` | traces the top edge of the LOWER-coloured region over stations Y0..Y1, fits a cubic, prints `bezier = [...]` and draws `boundary_N.png` (green = used stations, red = dropped outliers) |
| a single point | `--trace PX,PY` | `[y, z]` |
| a curve from your own points | `--fit-bezier PX,PY PX,PY ...` | `bezier = [...]` |
| a colour | `--sample PX,PY` | median `#RRGGBB` around the pixel |
| detail | `--zoom Y0,Y1,Z0,Z1` | an enlarged crop with a 0.25/0.5 m grid |

- `--boundary` works from the bottom of the window up: Z0 must sit inside the lower colour at every station
  you want traced; stations where it doesn't (behind the engine or wing) are skipped. Keep Y0..Y1 off the
  wing root and engine. Use colours sampled from the photo, not the intended paint colours.
- Edges are found to about a pixel; at 1,500 px across the aircraft that is ~3 cm. In the round-trip test
  (a render of a known spec, eyeballed landmarks `nose` + `fin_top_le`) the traced swoosh came back within
  7 cm along its length.
- Photo colours carry lighting. Sample sunlit, flat areas and expect to correct: white rarely samples as
  white, dark blues come out lighter. Pick the paint colour by judgement (or a published colour the user gives
  you), then compare previews with the photo.

## 3. Write the spec

- Curves: paste the fitted `bezier`; extend the ends to where the paint really starts and ends (a cheatline
  runs under the wing root even where the photo can't show it), using `below`/`above` for what lies past
  the ends.
- Stripes: trace both edges and use the mid-line with the measured width, or trace one edge and use
  `offset` curves (see `n421jw.toml`).
- Titles and registration: measure the centre and cap height with `--trace` on the top and bottom of the
  letters; pick the closest font you have. Registration goes where the photo has it, which is normally aft.
- Logos: ask the user for the artwork as a PNG (transparent background); a crop from a photo looks poor at
  8K. Place it with an `image` layer (`design-spec.md`), measuring centre and height on the photo.
- Preview (`preview_spec.py`) and put the preview next to the photo. Iterate on the spec, not the textures.

## Real airlines

Recreating a real airline's livery for your own sim is what most repaints are, but the airline's name, logo
and trade dress belong to the airline. Keep such specs and logo files out of this repo and don't publish the
result where the airline's or the painter's terms forbid it. The examples in `specs/examples/` are fictional.
