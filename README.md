# agentPaintshop

![agentPaintshop: describe a livery, fly it. A blueprint drawing of an A320 beside the finished Lumen Air livery in the simulator](docs/images/banner.webp)

A Claude skill for building **Fenix A319 / A320 / A321 liveries for Microsoft Flight Simulator 2024**
from a prompt, a logo, or reference photos, through to an installed, native MSFS 2024 livery package.
No MSFS SDK or Photoshop needed.

![White Airbus A320 with teal tail, engines and sharklets, parked at an airport in the simulator](docs/images/lumen_a320.webp)

*Lumen Air, a fictional airline, on the Fenix A320 in MSFS 2024. Built from
[`specs/examples/lumen_a320.toml`](specs/examples/lumen_a320.toml).*

> **Status:** pre-release. Checked in the sim on the A319, A320 and A321, CFM and IAE, sharklets and
> wingtip fences.

**Jump to:** [Requirements](#requirements) · [Install](#install) · [Example prompts](#example-prompts)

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
- Claude Code, with this repository installed as a skill ([Install](#install)). Other agents are untested.
- Disk and memory: the kit is ~25 GB unpacked; an 8K texture build peaks at ~5 GB RAM.

## Install

You need Git, Python 3.11 and everything under [Requirements](#requirements). Commands are for PowerShell.

### Claude Code (tested)

1. Clone the repository into your personal skills folder. Keep the folder name `agent-paintshop`:

   ```powershell
   git clone https://github.com/skillz9981/agentPaintshop.git "$HOME\.claude\skills\agent-paintshop"
   ```

2. Install the Python packages in a virtual environment:

   ```powershell
   cd "$HOME\.claude\skills\agent-paintshop"
   py -3.11 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt bpy==4.4.0
   ```

3. Start Claude Code **in that folder**, because build files go to `work/` in the folder you start from. In the
   desktop app, open the folder in the Code tab. Then type `/agent-paintshop`, or just describe the livery you want.

4. For the first run, let Claude check your setup:

   > /agent-paintshop Check my setup. My Fenix paint kit is in D:\FenixPaintKit. Use the Python in .venv.

To update, run `git pull` in the folder.

### Other agents (untested)

The workflow is a standard `SKILL.md` plus Python scripts, so other coding agents may be able to run it. **Only Claude
Code has been tested.** The agent must run on your Windows PC, be able to run commands, and be able to look at images.
Use the same steps with a different clone folder:

| agent | clone into | start it with |
|---|---|---|
| OpenAI Codex | `$HOME\.agents\skills\agent-paintshop` | `$agent-paintshop` |
| GitHub Copilot in VS Code | `$HOME\.copilot\skills\agent-paintshop` | `/agent-paintshop` |
| anything else | any folder, opened as the project | "Read SKILL.md and follow it to paint a livery." |

If you try one, please open an issue and say how it went.

## Example prompts

Say which aircraft, engine and wingtips you fly, and describe the look. Claude asks about anything missing.

**From a description**

> Paint a Fenix A320, CFM engines with sharklets, for the fictional Lumen Air. New design: white fuselage, deep coral
> tail sweeping down into the rear fuselage, thin navy accent line, registration N320LU. Show me two or three concepts
> first.

**With a logo**

> Make a livery for my virtual airline on the A321 IAE with sharklets, two-class cabin. The logo is C:\Art\logo.png: put
> it on the fin and match the engines to its main colour.

**From photos**

> Here are two side-on photos of a livery I like. Recreate it on my A319 CFM with wingtip fences, for my own sim.

**Reuse a design**

> Take specs/examples/lumen_a320.toml and put the same design on an A321 CFM with sharklets.

**Fix what you see in the sim**

> Here's a screenshot from the sim. The registration is too close to the rear door: move it aft and rebuild only what
> changed.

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
| `docs/images/` | banner and screenshot used in this README, and the social preview image |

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
Apart from what is visible in the banner and screenshot above, this repository contains no Fenix Simulations, Microsoft or
Asobo assets: the paint kit, meshes, textures and
file headers are read from the user's own installation at run time. The example airlines and their marks are
fictional and original to this repo.

Microsoft Flight Simulator 2024 © Microsoft Corporation. The banner, social preview and screenshot were created under Microsoft's
["Game Content Usage Rules"](https://www.xbox.com/en-US/developers/rules) using assets from Microsoft Flight Simulator 2024,
and they are not endorsed by or affiliated with Microsoft. They are not covered by this repository's MIT licence.

Recreating a real airline's livery for your own use is up to you; the airline's names, logos and trade dress
belong to it, so check before publishing such a livery.

Not affiliated with or endorsed by Fenix Simulations, Microsoft, Asobo Studio, Airbus or Anthropic.
"Fenix", "Microsoft Flight Simulator", "Airbus" and "Claude" are trademarks of their owners.
