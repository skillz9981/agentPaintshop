"""Quick 3D preview of a spec on the kit model (workflow step 4): paint at 2K, render with Blender.

    python scripts/preview_spec.py --spec specs/my_livery.toml --kit "<paint kit folder>" --out work/preview/my_livery
        [--overlay work/overlay/A320]   # add the kit weathering/details (else flat paint)
        [--res 2048] [--views left_front,right_side,tail_left]

Needs the Blender Python module (pip install bpy==4.4.0) and work/mesh/<type>/*.npz (mesh_export.py).
The kit has no wing, stabiliser, gear or flap mesh: previews show the fuselage, fin, engines and wingtips
only. Use the sim (or the Aircraft Capture Tool) for anything else.
"""
import argparse, os, sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from livery_spec import load_spec  # noqa: E402
from posmap import posmap  # noqa: E402
from variants import FBX, canonical_part  # noqa: E402

MESH = os.environ.get("FCP_MESH_DIR", "work/mesh")


def paint_textures(spec, res, out, overlay=None):
    os.makedirs(out, exist_ok=True)
    texel_m = 0.004 * 8192 / res
    for t in spec.variant.textures:
        if t.flat:
            continue
        npz = next((p for p in (f"{MESH}/{spec.aircraft['type']}/{t.part}.npz", f"{MESH}/{t.part}.npz")
                    if os.path.isfile(p)), None)
        if npz is None:
            sys.exit(f"mesh for {t.part} not found under {MESH}")
        pos, nrm, cov = posmap(npz, res)
        col = spec.paint(t.part, pos, texel_m=texel_m, side=np.abs(nrm[..., 0]))
        if overlay:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            os.environ["FCP_OVERLAY_DIR"] = overlay
            import build_textures as bt
            bt.MA = overlay
            pm, pa = bt.overlay_paths(t)
            M = np.asarray(Image.open(pm).convert("RGB").resize((res, res), Image.BOX), np.float32) / 255
            A = np.asarray(Image.open(pa).convert("RGB").resize((res, res), Image.BOX), np.float32) / 255
            if t.mesh_hide and os.path.isfile(pm.replace(".png", "_mesh.png")):     # gotcha 26
                Mm = np.asarray(Image.open(pm.replace(".png", "_mesh.png")).convert("RGB").resize((res, res), Image.BOX), np.float32) / 255
                Am = np.asarray(Image.open(pa.replace(".png", "_mesh.png")).convert("RGB").resize((res, res), Image.BOX), np.float32) / 255
                M = np.where(cov[..., None], Mm, M); A = np.where(cov[..., None], Am, A)
            col = col * M + A
        Image.fromarray((np.clip(col, 0, 1) * 255 + 0.5).astype(np.uint8)).save(f"{out}/{t.part}.png")
        print(f"painted {t.part}", flush=True)


def render(spec, kit, texdir, out, views):
    import math
    import bpy
    from mathutils import Vector
    lm = spec.variant.landmarks
    bpy.ops.wm.read_factory_settings(use_empty=True)
    kd = os.path.join(kit, "") if os.path.isfile(os.path.join(kit, FBX["A319"])) else kit
    for key in (spec.aircraft["type"], "Sharklets") if spec.aircraft["wing"] == "SL" else (spec.aircraft["type"],):
        bpy.ops.import_scene.fbx(filepath=os.path.join(kd, FBX[key]))
    engine = spec.aircraft["engine"]
    for o in list(bpy.data.objects):
        if o.type != "MESH":
            continue
        part = canonical_part(o.name)
        png = os.path.abspath(f"{texdir}/{part}.png")     # Blender does not resolve relative paths from our folder
        if part in ("CFM", "IAE") and part != engine or not os.path.isfile(png):
            bpy.data.objects.remove(o); continue
        mat = bpy.data.materials.new(part); mat.use_nodes = True
        nt = mat.node_tree; bsdf = nt.nodes["Principled BSDF"]; bsdf.inputs["Roughness"].default_value = 0.33
        tex = nt.nodes.new("ShaderNodeTexImage"); tex.image = bpy.data.images.load(png)
        uvn = nt.nodes.new("ShaderNodeUVMap"); uvn.uv_map = o.data.uv_layers[0].name
        nt.links.new(uvn.outputs["UV"], tex.inputs["Vector"]); nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        o.data.materials.clear(); o.data.materials.append(mat)
        for p in o.data.polygons:
            p.use_smooth = True
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = 24; sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 1400, 700
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.62, 0.68, 0.76, 1)
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sun.data.energy = 3.2
    sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(-35)); sc.collection.objects.link(sun)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
    mid, L = (lm.nose + lm.tail) / 2, lm.tail - lm.nose
    shots = {"left_front": ((-L, mid - 0.8 * L, 6), (0, mid + 0.1 * L, 2), 42),
             "right_side": ((1.35 * L, mid, 2.5), (0, mid, 2.2), 40),
             "tail_left": ((-17, lm.tail + 10, 9), (0, lm.fin_le_root, 3.5), 40)}
    os.makedirs(out, exist_ok=True)
    for v in views:
        loc, tgt, lens = shots[v]
        cam.location = Vector(loc)
        cam.rotation_euler = (Vector(tgt) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        sc.render.filepath = os.path.join(os.path.abspath(out), f"{v}.png")
        bpy.ops.render.render(write_still=True)
        print(f"rendered {sc.render.filepath}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True); ap.add_argument("--kit", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--overlay"); ap.add_argument("--res", type=int, default=2048)
    ap.add_argument("--views", default="left_front,right_side,tail_left")
    a = ap.parse_args()
    spec = load_spec(a.spec)
    tex = os.path.join(a.out, "tex")
    paint_textures(spec, a.res, tex, a.overlay)
    render(spec, a.kit, tex, a.out, a.views.split(","))


if __name__ == "__main__":
    main()
