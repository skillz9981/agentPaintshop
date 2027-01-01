# Third-party notices

## Shipped in this repository

| component | path | licence |
|---|---|---|
| DejaVu Sans Bold (unmodified) | `fonts/DejaVuSans-Bold.ttf` | Bitstream Vera licence; DejaVu changes public domain. Full text in `fonts/DejaVu-LICENSE.txt` |
| Simulator screenshot, and banners made from simulator screenshots | `docs/images/` | Not MIT. Show Microsoft Flight Simulator 2024 (© Microsoft Corporation) and the Fenix A320; shared under Microsoft's [Game Content Usage Rules](https://www.xbox.com/en-US/developers/rules) |

Everything else in the repository (code, docs, specs, the example marks in `specs/examples/assets/`) is
original work under the MIT licence in `LICENSE`.

## Installed by the user (not redistributed)

| package | used for | licence |
|---|---|---|
| numpy | arrays | BSD-3-Clause (bundled parts: 0BSD, MIT, Zlib, CC0) |
| scipy | filters, k-d tree | BSD-3-Clause |
| Pillow | images, fonts | MIT-CMU (HPND) |
| attrs | needed by psd-tools | MIT |
| pytest, optional | running the tests | MIT |
| numba (+ llvmlite) | rasterising, BC1 encoding | BSD-2-Clause; llvmlite also Apache-2.0 WITH LLVM-exception |
| psd-tools | its compiled RLE decoder only | MIT |
| texture2ddecoder | verifying written KTX2 files | MIT |
| bpy (Blender as a Python module), optional | mesh export and previews | GPL-3.0 (package metadata) |

`bpy` is imported by `scripts/mesh_export.py` and `scripts/preview_spec.py` (and probed by `scripts/livery.py`);
it is never bundled. The MIT-licensed scripts are compatible with the GPL when a
user runs them together with Blender.

## Not included, and never to be committed

The Fenix A320-family paint kit (PSB/PSD files, FBX meshes, documentation), Fenix's installed liveries and
textures, and anything derived from them (exported meshes, kit overlays, KTX2 headers, built textures and
packages). The scripts read these from the user's own machine at run time and write their output to `work/`,
which `.gitignore` excludes.

Trademarks (Fenix, Microsoft Flight Simulator, Airbus, Claude and any airline names) belong to their owners;
this project is not affiliated with or endorsed by any of them.
