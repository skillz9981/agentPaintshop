"""One command for the whole pipeline (SKILL.md steps 3-6).

    python scripts/livery.py doctor  [--kit "C:/Fenix/A320 Paint Kit"]
    python scripts/livery.py check   specs/my.toml
    python scripts/livery.py preview specs/my.toml --kit "C:/Fenix/A320 Paint Kit"
    python scripts/livery.py build   specs/my.toml --kit "C:/Fenix/A320 Paint Kit" [--install] [--thumbs DIR]
                                     [--only A320_TAIL_ALBD,...]
    python scripts/livery.py clean   specs/my.toml [--overlays] [--yes]

doctor   checks this machine: Python packages, Blender module, Community folder, a Fenix livery to copy the
         KTX2 header from, and the paint kit files.
check    validates the spec and prints the variant's textures.
preview  meshes (once per type) + kit overlays (cached) + a 2K Blender preview in work/preview/<id>/.
build    meshes + overlays + 8K textures (work/build/<id>/texture) + package (work/package/), and with
         --install copies it into the MSFS 2024 Community folder. --only rebuilds just those textures and
         repackages with the rest.
clean    lists what a finished livery left in work/ (textures, package copy, previews, thumbnails, photo
         calibration) and its size; --overlays adds the type's kit overlay cache, which other liveries of that
         type reuse. Nothing is deleted without --yes, and never unless the livery is installed. The spec, its
         artwork and the installed livery are never touched.

Everything generated lives under work/ (git-ignored; it is derived from the Fenix kit and must never be
committed). Overlays are cached per type and [kit] options in work/overlay/<TYPE>-<hash>/.
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from livery_spec import SpecError, load_spec  # noqa: E402
from variants import FBX  # noqa: E402

WORK = os.environ.get("FCP_WORK", "work")


def run(args, **env):
    print("+", " ".join(os.path.basename(a) if i == 0 else a for i, a in enumerate(args)), flush=True)
    r = subprocess.run([sys.executable] + args, env={**os.environ, **{k: str(v) for k, v in env.items()}})
    if r.returncode:
        sys.exit(f"step failed ({os.path.basename(args[0])}, exit {r.returncode})")


def kit_root(kit):
    for d in (kit, os.path.dirname(os.path.abspath(kit))):
        if os.path.isfile(os.path.join(d, FBX["Sharklets"])):
            return d
    sys.exit(f"{FBX['Sharklets']!r} not found in {kit}: pass the paint kit folder (the one with the *PUBLIC.fbx files)")


def ensure_meshes(spec, kit):
    t = spec.aircraft["type"]
    out = os.path.join(WORK, "mesh", t)
    need = spec.variant.mesh_parts
    if all(os.path.isfile(os.path.join(out, f"{p}.npz")) for p in need):
        return out
    try:
        import bpy  # noqa: F401
    except ImportError:
        sys.exit("exporting the kit meshes needs Blender's Python module: pip install bpy==4.4.0 (SKILL.md step 0)")
    root = kit_root(kit)
    run([os.path.join(HERE, "mesh_export.py"), "--", out, os.path.join(root, FBX[t]), os.path.join(root, FBX["Sharklets"])])
    missing = [p for p in need if not os.path.isfile(os.path.join(out, f"{p}.npz"))]
    if missing:
        sys.exit(f"mesh export did not produce {missing}")
    return out


def overlay_dir(spec):
    key = json.dumps({"bare": spec.kit["hide_bare_metal"], "hide": sorted(spec.kit["hide"]),
                      "show": sorted(spec.kit["show"])}, sort_keys=True)
    return os.path.join(WORK, "overlay", f"{spec.aircraft['type']}-{hashlib.sha1(key.encode()).hexdigest()[:6]}")


def doctor(kit):
    ok = True

    def line(good, what, hint=""):
        nonlocal ok
        ok &= bool(good)
        print(f"  [{'ok' if good else '!!'}] {what}" + ("" if good or not hint else f"  -> {hint}"))

    print(f"Python {sys.version.split()[0]}")
    for mod in ("numpy", "scipy", "PIL", "numba", "psd_tools", "texture2ddecoder"):
        try:
            __import__(mod); line(True, mod)
        except ImportError:
            line(False, mod, "pip install -r requirements.txt")
    try:
        import bpy  # noqa: F401
        line(True, "bpy (Blender module: previews, mesh export)")
        print("       (a NumPy 1.x / \"Unable to initialise audio\" message from Blender is harmless: only its audio part,\n"
              "       which isn't used here, is affected)")
    except ImportError:
        line(False, "bpy (Blender module: previews, mesh export)", "pip install bpy==4.4.0 (needs Python 3.11)")
    from make_package import community_dir
    com = community_dir()
    line(com and os.path.isdir(com), f"Community folder: {com}", "pass --community <folder>")
    if com and os.path.isdir(com):
        import build_textures
        try:
            build_textures.ref_header()
            line(True, "KTX2 header from a Fenix livery (cached in work/ref/)")
        except SystemExit as e:
            line(False, "KTX2 header", str(e))
    if kit:
        root = kit_root(kit)
        for t, f in FBX.items():
            line(os.path.isfile(os.path.join(root, f)), f"kit: {f}")
        psd = os.path.join(root, "Photoshop Files")
        line(os.path.isdir(psd), "kit: Photoshop Files/")
    print("ready" if ok else "fix the items marked !! first")


def leftovers(spec, overlays=False):
    """Folders under work/ that only exist to build this livery; with overlays, also the type's overlay caches."""
    from make_package import package_name
    sid = spec.livery["id"]
    if not sid or sid in (".", "..") or set(sid) & set("/\\:"):
        sys.exit(f"livery id {sid!r} is not a plain folder name")
    dirs = [os.path.join(WORK, d, sid) for d in ("build", "preview", "thumbs", "photo")]
    dirs.append(os.path.join(WORK, "package", package_name(spec)))
    if overlays:
        dirs += sorted(glob.glob(os.path.join(WORK, "overlay", f"{spec.aircraft['type']}-*")))
    return [d for d in dirs if os.path.isdir(d)]


def folder_mb(d):
    return sum(os.path.getsize(os.path.join(p, f)) for p, _, fs in os.walk(d) for f in fs) / 1e6


def clean(spec, overlays=False, yes=False):
    from make_package import community_dir, package_name
    dirs = leftovers(spec, overlays)
    if not dirs:
        print("nothing to clean"); return
    for d in dirs:
        print(f"  {folder_mb(d):8.1f} MB  {d}")
    print(f"  {sum(map(folder_mb, dirs)):8.1f} MB  total")
    if not yes:
        print("nothing deleted: add --yes to delete these permanently"); return
    com = community_dir()
    dst = os.path.join(com, package_name(spec)) if com else None
    if not dst or not os.path.isfile(os.path.join(dst, "layout.json")):
        sys.exit("nothing deleted: this livery is not installed, so work/ may hold the only copy")
    with open(os.path.join(dst, "layout.json"), encoding="utf-8") as f:
        files = json.load(f)["content"]
    bad = [c["path"] for c in files if not os.path.isfile(os.path.join(dst, c["path"]))
           or os.path.getsize(os.path.join(dst, c["path"])) != c["size"]]
    if bad or not files:
        sys.exit(f"nothing deleted: the installed livery is incomplete ({bad[:3]})")
    for d in dirs:
        shutil.rmtree(d)
    print(f"deleted; the installed livery is still in {dst}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("doctor", "check", "preview", "build", "clean"))
    ap.add_argument("spec", nargs="?")
    ap.add_argument("--kit", help="paint kit folder (holds 'Photoshop Files/' and the *PUBLIC.fbx files)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--only", default="", help="build: comma-separated texture names to rebuild")
    ap.add_argument("--install", action="store_true", help="build: copy the package into the Community folder")
    ap.add_argument("--thumbs", help="build: folder with thumbnail.png / thumbnail_button.png / thumbnail_side.png")
    ap.add_argument("--views", default="left_front,right_side,tail_left", help="preview: camera views")
    ap.add_argument("--community", help="MSFS 2024 Community folder, if it isn't found from UserCfg.opt")
    ap.add_argument("--overlays", action="store_true", help="clean: also the type's kit overlay cache (shared)")
    ap.add_argument("--yes", action="store_true", help="clean: really delete (otherwise only list)")
    a = ap.parse_args()
    if a.community:
        os.environ["FCP_COMMUNITY"] = a.community
    if a.cmd == "doctor":
        return doctor(a.kit)
    if not a.spec:
        ap.error("a spec file is required")

    try:
        spec = load_spec(a.spec)
    except SpecError as e:
        sys.exit(f"spec error: {e}")
    sid = spec.livery["id"]
    v = spec.variant
    print(f"{a.spec}: {spec.livery['name']} - {v.type} {v.engine} {v.wing}{' ' + v.cabin if v.cabin else ''}"
          f"{' (designed on the ' + spec.designed_for + ')' if spec.designed_for != v.type else ''}")
    if a.cmd == "check":
        for t in v.textures:
            print(f"  {t.name:28s} {t.size:5d}  {'flat colour' if t.flat else t.kit_file}")
        return
    if a.cmd == "clean":
        return clean(spec, a.overlays, a.yes)
    if not a.kit:
        ap.error("--kit is required for preview and build")

    mesh = ensure_meshes(spec, a.kit)
    ov = overlay_dir(spec)
    run([os.path.join(HERE, "overlay.py"), "--spec", a.spec, "--kit", a.kit, "--out", ov, "--jobs", str(a.jobs)])

    if a.cmd == "preview":
        try:
            import bpy  # noqa: F401
        except ImportError:
            sys.exit("previews need Blender's Python module: pip install bpy==4.4.0")
        out = os.path.join(WORK, "preview", sid)
        run([os.path.join(HERE, "preview_spec.py"), "--spec", a.spec, "--kit", a.kit, "--out", out, "--overlay", ov,
             "--views", a.views], FCP_MESH_DIR=os.path.dirname(mesh))
        print(f"previews in {out}/ - look at every view before building")
        return

    tex = os.path.join(WORK, "build", sid, "texture")
    args = [os.path.join(HERE, "build_textures.py"), tex, "--spec", a.spec, "--overlay", ov,
            "--mesh", os.path.dirname(mesh), "--preview", "1024"]
    if a.only:
        args += ["--only", a.only]
    run(args)
    missing = [t.name for t in v.textures if not os.path.isfile(os.path.join(tex, f"{t.name}.PNG.KTX2"))]
    if missing:
        sys.exit(f"not built yet: {missing} (run build without --only first)")
    pkg = [os.path.join(HERE, "make_package.py"), "--spec", a.spec, "--textures", tex,
           "--out", os.path.join(WORK, "package")]
    if a.thumbs:
        pkg += ["--thumbs", a.thumbs]
    if a.install:
        pkg += ["--install"]
    run(pkg)


if __name__ == "__main__":
    main()
