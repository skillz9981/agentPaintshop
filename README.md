# agentPaintshop

A Claude skill for building **Fenix A319 / A320 / A321 liveries for Microsoft Flight Simulator 2024**
from a prompt, a logo, or reference photos, through to an installed, native MSFS 2024 livery package.
No MSFS SDK or Photoshop needed.

![White Airbus A320 with teal tail, engines and sharklets, parked at an airport in the simulator](docs/images/lumen_a320.webp)

*Lumen Air, a fictional airline, on the Fenix A320 in MSFS 2024. Built from
[`specs/examples/lumen_a320.toml`](specs/examples/lumen_a320.toml).*

> **Status:** pre-release. Checked in the sim on the A319, A320 and A321, CFM and IAE, sharklets and
> wingtip fences.

## How it works

1. You describe a livery to Claude (Claude Code on Windows), hand it a logo, or show it photos.
2. Claude writes a **design spec** (`specs/*.toml`): colours, curves, stripes, text and logos in aircraft
   metres, independent of texture layout. One design fits all three fuselage lengths.
3. The scripts paint the spec **in 3D** on the paint kit's own meshes, composite it with the kit's panel lines,
   weathering and details (read straight from Fenix's PSB files, no Photoshop), and write MSFS 2024 KTX2
   textures, `livery.cfg`, `layout.json` and `manifest.json`.
4. The package is installed into your Community folder; you check it in the sim and Claude fixes what you see.

```
python scripts/livery.py doctor  --kit "<paint kit>"
python scripts/livery.py preview specs/my_livery.toml --kit "<paint kit>"
python scripts/livery.py build   specs/my_livery.toml --kit "<paint kit>" --install
```

`SKILL.md` is the workflow Claude follows; `references/` holds the spec format, the photo workflow, the Fenix
livery format and the gotchas.

## Requirements

- Windows PC with MSFS 2024 and the Fenix A320 family (native 2024 version), with at least one Fenix-made
  livery installed (its KTX2 header is reused).
- The **Fenix paint kit**, downloaded by you from Fenix. It is not included and nothing derived from it is
  ever committed; everything generated stays in `work/` (git-ignored).
- Python 3.11 and `pip install -r requirements.txt` (exact, tested versions), plus Blender's Python module
  (`pip install bpy==4.4.0`) for previews and the one-time mesh export. That bpy release needs Python 3.11; the
  rest also installs on 3.12 to 3.14. Blender prints a long "compiled using NumPy 1.x" error and "Unable to initialise
  audio" when it loads: that is harmless, because only its audio part is affected and nothing here uses it.
- Claude Code, with this repository as a skill.
- Disk and memory: the kit is ~25 GB unpacked; an 8K texture build peaks at ~5 GB RAM.

## Repository

| path | contents |
|---|---|
| `SKILL.md` | the workflow |
| `scripts/livery.py` | one command for check / preview / build / install |
| `scripts/` | spec painter, kit compositor, texture builder, packager, photo calibration, diagnostics |
| `specs/` | `n421jw.toml` (the first livery built with this), test specs, `examples/` (fictional airlines) |
| `references/` | spec format, photo workflow, Fenix livery format, gotchas |
| `tests/` | `pip install -r requirements-dev.txt`, then `python -m pytest tests` (no kit needed); `regress_n421jw.py` (with the kit) |
| `fonts/` | DejaVu Sans Bold for titles and registrations |
| `docs/images/` | screenshot used in this README |

## Safety

- Claude runs these scripts on your PC. They read the paint kit and your Fenix install, write to `work/`, and with
  `--install` replace this livery's own folder in Community. `clean --yes` permanently deletes a livery's build files.
- Specs from other people are checked when they load: they can't name folders or files outside their own
  (`references/design-spec.md`). Still, open a stranger's spec and images before building; a huge image can
  use up your memory.

## Known limits

- Built from Fenix's V2 paint kit. A newer kit may rename layers: compare
  `python scripts/psb_overlay.py KIT --list` with `scripts/variants.py`.
- Thumbnails are captured by hand in the sim. The side camera in `templates/thumbnail_preset.xml` is a starting point
  and may need adjusting.

## Legal

Code and docs are MIT-licensed (`LICENSE`). Third-party components are listed in `THIRD_PARTY_NOTICES.md`.
Apart from what is visible in the screenshot above, this repository contains no Fenix Simulations, Microsoft or
Asobo assets: the paint kit, meshes, textures and
file headers are read from the user's own installation at run time. The example airlines and their marks are
fictional and original to this repo.

Microsoft Flight Simulator 2024 © Microsoft Corporation. The screenshot was created under Microsoft's
["Game Content Usage Rules"](https://www.xbox.com/en-US/developers/rules) using assets from Microsoft Flight Simulator 2024,
and it is not endorsed by or affiliated with Microsoft. It is not covered by this repository's MIT licence.

Recreating a real airline's livery for your own use is up to you; the airline's names, logos and trade dress
belong to it, so check before publishing such a livery.

Not affiliated with or endorsed by Fenix Simulations, Microsoft, Asobo Studio, Airbus or Anthropic.
"Fenix", "Microsoft Flight Simulator", "Airbus" and "Claude" are trademarks of their owners.
