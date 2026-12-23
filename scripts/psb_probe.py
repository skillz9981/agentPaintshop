"""Which kit layers cover given canvas pixels (find the layer behind an artefact, gotcha 9):
    python scripts/psb_probe.py KIT.psb X,Y [X,Y ...]      (full-resolution canvas pixels)
Prints index, name, blend mode, opacity and alpha:RGB at each point for every layer that touches one.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from psb_overlay import parse, ChannelReader  # noqa: E402
if len(sys.argv) < 3:
    sys.exit(__doc__)
P = parse(sys.argv[1])
pts = [tuple(map(int, p.split(","))) for p in sys.argv[2:]]
for ly in P["layers"]:
    if ly.right - ly.left <= 0 or ly.hidden: continue
    hits = []
    for (x, y) in pts:
        if not (ly.left <= x < ly.right and ly.top <= y < ly.bottom): hits.append("-"); continue
        cid = -1 if -1 in ly.offs else 0
        off, clen = ly.offs[cid]
        r = ChannelReader(P["f"], P["psb"], off, clen, ly.right - ly.left, ly.bottom - ly.top)
        a = r.rows(y - ly.top, y - ly.top + 1)[0, x - ly.left]
        rgb = [ChannelReader(P["f"], P["psb"], *ly.offs[c], ly.right - ly.left, ly.bottom - ly.top).rows(y - ly.top, y - ly.top + 1)[0, x - ly.left] for c in (0, 1, 2)]
        hits.append(f"a{a}:{rgb[0]},{rgb[1]},{rgb[2]}" if a else ".")
    if any(h not in "-." for h in hits):
        print(ly.idx, repr(ly.name), ly.blend, ly.opacity, hits)
