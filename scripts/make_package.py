"""Assemble (and optionally install) the MSFS 2024 Community package for a spec.

    python scripts/make_package.py --spec specs/n421jw.toml --textures work/build/texture \\
        [--thumbs work/thumbs] [--out work/package] [--install]

Package layout (native MSFS 2024 Fenix livery, gotcha 1):
    <package>/manifest.json, layout.json
    <package>/SimObjects/Airplanes/FNX_32X/liveries/<creator>/<id>/livery.cfg
                                                              /texture/*.PNG.KTX2 (+ .json)
                                                              /thumbnail/thumbnail*.png
The package folder is fnx-livery-<id> unless the spec sets livery.package.
--install copies it into the MSFS 2024 Community folder (found from UserCfg.opt) and always rewrites
layout.json from the files actually on disk there (gotcha 5).
"""
import argparse, json, os, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from livery_spec import folder_name, load_spec  # noqa: E402

THUMBS = ("thumbnail.png", "thumbnail_side.png", "thumbnail_button.png")


def community_dir():
    """MSFS 2024 Community folder: FCP_COMMUNITY, else InstalledPackagesPath from UserCfg.opt (MS Store or
    Steam), else None."""
    if os.environ.get("FCP_COMMUNITY"):
        return os.environ["FCP_COMMUNITY"]
    candidates = [os.path.expandvars(r"%LOCALAPPDATA%\Packages\Microsoft.Limitless_8wekyb3d8bbwe\LocalCache\UserCfg.opt"),
                  os.path.expandvars(r"%APPDATA%\Microsoft Flight Simulator 2024\UserCfg.opt")]
    for cfg in candidates:
        if os.path.isfile(cfg):
            for line in open(cfg, encoding="utf-8", errors="ignore"):
                if line.strip().startswith("InstalledPackagesPath"):
                    return os.path.join(line.split('"')[1], "Community")
    return None


def livery_cfg(spec):
    v = spec.variant
    reg = spec.livery.get("registration", "")
    lines = ["[SELECTION]", f'required_tags = "{v.tags}"', "", "[GENERAL]", f'name = "{spec.livery["name"]}"', "",
             "[FLTSIM]"]
    if reg:
        lines.append(f'atc_id = "{reg}"')
    for k, val in spec.atc.items():
        lines.append(f'{k} = "{val}"')
    if spec.fnx:
        lines.append("")
    for k, val in spec.fnx.items():
        lines.append(f'{k} = "{val}"' if isinstance(val, str) else f"{k} = {int(val) if isinstance(val, bool) else val}")
    return "\n".join(lines) + "\n"


def filetime(path):
    return int((os.path.getmtime(path) + 11644473600) * 1e7)


def write_layout(pkg, spec):
    content, total = [], 0
    for dp, _, files in os.walk(pkg):
        for fn in sorted(files):
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, pkg).replace(os.sep, "/")
            if rel in ("layout.json", "manifest.json"):
                continue
            size = os.path.getsize(p); total += size
            content.append({"path": rel, "size": size, "date": filetime(p)})
    content.sort(key=lambda c: c["path"])
    with open(os.path.join(pkg, "layout.json"), "w") as f:
        json.dump({"content": content}, f, indent=2)
    v = spec.variant
    manifest = {
        "dependencies": [],
        "content_type": "LIVERY",
        "title": spec.livery.get("title", f"Fenix {v.type} {v.engine} {v.wing} - {spec.livery['name']}"),
        "manufacturer": "Airbus",
        "creator": spec.livery.get("author", spec.livery.get("creator", "")),
        "package_version": spec.livery.get("version", "1.0.0"),
        "minimum_game_version": "1.4.20",
        "minimum_compatibility_version": "4.20.0.73",
        "builder": "Microsoft Flight Simulator 2024",
        "release_notes": {"neutral": {"LastUpdate": "", "OlderHistory": ""}},
        "total_package_size": f"{total:020d}",
    }
    with open(os.path.join(pkg, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    return len(content), total


def package_name(spec):
    if "package" in spec.livery:
        return folder_name(spec.livery["package"], "livery.package")
    return "fnx-livery-" + folder_name(spec.livery["id"], "livery.id")


def child_dir(parent, name):
    """parent/name, refusing anything that isn't directly inside parent: callers delete this folder."""
    parent = os.path.abspath(parent)
    p = os.path.abspath(os.path.join(parent, name))
    if os.path.dirname(p) != parent or os.path.basename(p) != name:
        sys.exit(f"refusing to use {p}: not a folder directly inside {parent}")
    return p


def build_package(spec, textures, thumbs, out):
    creator = folder_name(spec.livery.get("creator", "custom"), "livery.creator")
    pkg = child_dir(out, package_name(spec))
    if os.path.exists(pkg):
        shutil.rmtree(pkg)
    liv = os.path.join(pkg, "SimObjects", "Airplanes", "FNX_32X", "liveries",
                       creator, spec.livery["id"])
    os.makedirs(os.path.join(liv, "texture"))
    with open(os.path.join(liv, "livery.cfg"), "w", newline="\r\n") as f:
        f.write(livery_cfg(spec))
    expected = {f"{t.name}.PNG.KTX2" for t in spec.variant.textures}
    found = set(os.listdir(textures))
    missing = expected - found
    if missing:
        sys.exit(f"missing textures in {textures}: {sorted(missing)}")
    for fn in sorted(expected):
        for name in (fn, fn + ".json"):
            if name in found:
                shutil.copy2(os.path.join(textures, name), os.path.join(liv, "texture", name))
    if thumbs:
        os.makedirs(os.path.join(liv, "thumbnail"))
        for fn in THUMBS:
            src = os.path.join(thumbs, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(liv, "thumbnail", fn))
            else:
                print(f"note: {fn} missing (capture it in the sim: references/gotchas.md #16)")
    n, total = write_layout(pkg, spec)
    print(f"{pkg}: {n} files, {total / 1e6:.1f} MB")
    return pkg


def install(spec, pkg, community=None):
    community = community or community_dir()
    if not community or not os.path.isdir(community):
        sys.exit("Community folder not found; pass --community")
    dst = child_dir(community, package_name(spec))
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(pkg, dst)
    n, total = write_layout(dst, spec)          # dates/sizes as they are on disk in Community
    print(f"installed {dst} ({n} files). Restart MSFS to load it.")
    return dst


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True); ap.add_argument("--textures", required=True)
    ap.add_argument("--thumbs"); ap.add_argument("--out", default="work/package")
    ap.add_argument("--install", action="store_true"); ap.add_argument("--community")
    ap.add_argument("--print-cfg", action="store_true", help="print livery.cfg and exit")
    a = ap.parse_args()
    spec = load_spec(a.spec)
    if a.print_cfg:
        print(livery_cfg(spec)); return
    pkg = build_package(spec, a.textures, a.thumbs, a.out)
    if a.install:
        install(spec, pkg, a.community)


if __name__ == "__main__":
    main()
