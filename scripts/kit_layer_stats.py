"""Per-layer alpha/colour in a canvas window, to find which kit layer causes an artefact:
    python scripts/kit_layer_stats.py KIT.psb x0 y0 x1 y1   (full-res canvas pixels)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402
from psb_overlay import parse, layer_paths, Ctx
if len(sys.argv) < 6:
    sys.exit(__doc__)
P = parse(sys.argv[1]); x0, y0, x1, y1 = map(int, sys.argv[2:6])
paths = layer_paths(P["layers"]); ctx = Ctx(P, -1, 1)
for ly in reversed(P["layers"]):
    if ly.section == 3 or ly.right - ly.left <= 0: continue
    rgb, a = ctx.layer_rgba(ly, y0, y1)
    a = a[:, x0:x1]; c = rgb[:, x0:x1]
    if a.max() > 0.02:
        w = a[..., None]
        col = (c * w).sum((0, 1)) / max(w.sum(), 1e-6)
        print(f"{ly.idx:4d} {'H' if ly.hidden else ' '} {ly.blend} op={ly.opacity:3d} mask={'y' if ly.mask else 'n'} "
              f"alpha mean {a.mean():.2f} std {a.std():.2f}  rgb {np.round(col*255).astype(int)}  {paths.get(ly.idx)}")
