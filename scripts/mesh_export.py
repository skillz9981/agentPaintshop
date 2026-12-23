"""Export triangulated mesh positions/normals/UVs from the Fenix paint-kit FBX files to .npz.

Run (Blender as a Python module, `pip install bpy==4.4.0`):
    python scripts/mesh_export.py -- work/mesh/A320 "<kit>/A320 V2 Fuselage PUBLIC.fbx" "<kit>/A32X Sharklets PUBLIC.fbx"
One folder per aircraft type (build_textures looks in work/mesh/<type>/). Object names are normalised
(A320 kit: 'Fuse_1' -> FUSE_1).
"""
import argparse
import os
import sys

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("out_dir", help="folder for the .npz files, e.g. work/mesh/A320")
ap.add_argument("fbx", nargs="+", help="paint-kit FBX files")
args = ap.parse_args()          # before the slow Blender import, so --help works without it

import bpy  # noqa: E402
import bmesh  # noqa: E402
import numpy as np  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from variants import canonical_part  # noqa: E402

out_dir, fbxs = args.out_dir, args.fbx
os.makedirs(out_dir, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
for fn in fbxs:
    bpy.ops.import_scene.fbx(filepath=fn)

for o in bpy.data.objects:
    if o.type != "MESH":
        continue
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.transform(o.matrix_world)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    uv_layer = bm.loops.layers.uv[0]  # first UV set is the texture UV
    tris = [f for f in bm.faces]
    pos = np.array([[l.vert.co[:] for l in f.loops] for f in tris], np.float32)        # (T,3,3)
    nrm = np.array([[l.vert.normal[:] for l in f.loops] for f in tris], np.float32)    # (T,3,3)
    uv = np.array([[l[uv_layer].uv[:] for l in f.loops] for f in tris], np.float32)    # (T,3,2)
    np.savez_compressed(f"{out_dir}/{canonical_part(o.name)}.npz", pos=pos, nrm=nrm, uv=uv)
    print(o.name, pos.shape, "uv range", uv[..., 0].min(), uv[..., 0].max(), uv[..., 1].min(), uv[..., 1].max())
    bm.free()
