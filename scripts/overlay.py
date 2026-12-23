"""Build the kit overlays (M, A) a spec needs, one pair of PNGs per output texture.

    python scripts/overlay.py --spec specs/my_livery.toml --kit "C:/Fenix/A320 Paint Kit" --out work/overlay/a320

Writes OUT/<TEXTURE>_M.png and OUT/<TEXTURE>_A.png (e.g. A320_FUSE_1_ALBD_M.png). Kit files shared by several
textures (the main fuselage PSB) are composited once and split into tiles. Overlays depend only on the
variant and the [kit] options, not on the design, so they are cached: an existing complete set is reused
unless --force. Run time on a modern PC: a few minutes per fuselage kit with --jobs 4.

The kit folder is the one holding "Photoshop Files/" (or that folder itself).
"""
import argparse, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from livery_spec import load_spec  # noqa: E402
from psb_overlay import run_overlay  # noqa: E402
from variants import BARE_METAL  # noqa: E402


def kit_dir(path):
    for d in (os.path.join(path, "Photoshop Files"), path):
        if os.path.isdir(d):
            return d
    sys.exit(f"kit folder not found: {path}")


def hidden_layers(spec, kit_file):
    """Layers to hide in one kit file: the bare-metal list (if asked) plus spec kit.hide, minus kit.show.
    kit.hide / kit.show entries are "KITFILE:group/path/layer"."""
    def mine(lst):
        return [e.split(":", 1)[1] for e in lst if e.split(":", 1)[0] == kit_file]
    hide = []
    if spec.kit["hide_bare_metal"] and kit_file in BARE_METAL:
        hide += BARE_METAL[kit_file]["layers"]
        if not BARE_METAL[kit_file]["validated"]:
            print(f"  note: the bare-metal list for {kit_file} is not sim-validated yet; check the result in the sim")
    hide += mine(spec.kit["hide"])
    show = set(mine(spec.kit["show"]))
    return [h for h in hide if h not in show]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True); ap.add_argument("--kit", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--only", default="", help="comma-separated texture names")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    spec = load_spec(a.spec)
    kd = kit_dir(a.kit)
    os.makedirs(a.out, exist_ok=True)
    wanted = [t for t in spec.variant.textures if not a.only or t.name in a.only.split(",")]
    by_file = {}
    for t in wanted:
        by_file.setdefault(t.kit_file, []).append(t)
    stamp_path = os.path.join(a.out, "overlay.json")
    stamp = json.load(open(stamp_path)) if os.path.isfile(stamp_path) else {}
    for kit_file, texs in by_file.items():
        hide = hidden_layers(spec, kit_file)
        key = {"base": texs[0].base_layer, "hide": sorted(hide), "tiles": texs[0].tiles}
        done = all(os.path.isfile(os.path.join(a.out, f"{t.name}_{k}{s}.png")) for t in texs for k in "MA"
                   for s in ([""] + (["_mesh"] if t.mesh_hide else [])))
        if done and stamp.get(kit_file) == key and not a.force:
            print(f"{kit_file}: cached"); continue
        print(f"{kit_file}: base {texs[0].base_layer!r}, hiding {len(hide)} layer(s)", flush=True)
        prefix = os.path.join(a.out, "_" + os.path.splitext(kit_file)[0])
        t0 = time.time()
        outs = run_overlay(os.path.join(kd, kit_file), texs[0].base_layer, hide, prefix, texs[0].tiles,
                           jobs=a.jobs, log=lambda m: print(m, flush=True))
        for t in texs:
            for k in "MA":
                os.replace(f"{prefix}_{k}_{t.tile}.png", os.path.join(a.out, f"{t.name}_{k}.png"))
        # textures whose mesh area needs extra layers hidden (A321 FUSE_4 under the flap fill): second pass
        for extra in sorted({t.mesh_hide for t in texs if t.mesh_hide}):
            print(f"{kit_file}: second pass hiding {list(extra)} under the mesh", flush=True)
            run_overlay(os.path.join(kd, kit_file), texs[0].base_layer, hide + list(extra), prefix + "_mesh",
                        texs[0].tiles, jobs=a.jobs, log=lambda m: print(m, flush=True))
            for t in texs:
                for k in "MA":
                    src = f"{prefix}_mesh_{k}_{t.tile}.png"
                    if t.mesh_hide == extra:
                        os.replace(src, os.path.join(a.out, f"{t.name}_{k}_mesh.png"))
                    elif os.path.exists(src):
                        os.remove(src)
            for k in "MA":
                try:
                    os.remove(f"{prefix}_mesh_{k}.npy")
                except OSError:
                    pass
        for leftover in (f"{prefix}_{k}_{i}.png" for k in "MA" for i in range(1, texs[0].tiles + 1)):
            if os.path.exists(leftover):
                os.remove(leftover)
        for k in "MA":
            try:
                os.remove(f"{prefix}_{k}.npy")
            except OSError:
                pass
        stamp[kit_file] = key
        json.dump(stamp, open(stamp_path, "w"), indent=2)
        print(f"{kit_file}: done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
