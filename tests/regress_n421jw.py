"""Regression test: rebuild N421JW from specs/n421jw.toml and compare it with the installed package.

Needs the user's own data (none of it is in this repo):
  --overlay    psb_overlay.py output (fuse2_M_1.png ... stabs_A_1.png)        [env FCP_OVERLAY_DIR]
  --mesh       mesh_export.py output (FUSE_1.npz ...)                         [env FCP_MESH_DIR, default work/mesh]
  --ref-ktx2   any BC1 albedo KTX2 from the user's Fenix install (header donor) [env FCP_REF_KTX2]
  --installed  the installed n421jw-exec livery folder (holds texture/)

    python tests/regress_n421jw.py --overlay C:/Temp/FenixA320Paintkit/_livery_build/ma --installed <...>/n421jw-exec

Builds each texture into work/regress/texture (one at a time: an 8K build peaks at ~5 GB), decodes the new
and the installed KTX2, and reports byte equality and pixel differences. Pass = every texture within
--max-mean (default 0.5/255 mean abs diff) and --max-pct (default 0.1 % of texels differ by > 8/255).
Writes work/regress/report.md and a diff heat-map PNG per texture that is not byte-identical.
"""
import argparse, glob, os, struct, sys, time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "scripts"))


def community_dir():
    """Community folder of MSFS 2024 (MS Store or InstalledPackagesPath from UserCfg.opt), or None."""
    base = os.path.expandvars(r"%LOCALAPPDATA%\Packages\Microsoft.Limitless_8wekyb3d8bbwe\LocalCache")
    for cfg in (os.path.join(base, "UserCfg.opt"),
                os.path.expandvars(r"%APPDATA%\Microsoft Flight Simulator 2024\UserCfg.opt")):
        if os.path.isfile(cfg):
            for line in open(cfg, encoding="utf-8", errors="ignore"):
                if line.strip().startswith("InstalledPackagesPath"):
                    return os.path.join(line.split('"')[1], "Community")
    return None


def read_ktx2_bc1(path):
    b = open(path, "rb").read()
    vk, w, h = struct.unpack_from("<I", b, 12)[0], *struct.unpack_from("<II", b, 20)
    off, length = struct.unpack_from("<QQ", b, 80)
    assert vk == 133, f"{path}: vkFormat {vk}, expected 133 (BC1)"
    return b, w, h, b[off:off + length]


def decode(path):
    import texture2ddecoder
    _, w, h, data = read_ktx2_bc1(path)
    bgra = np.frombuffer(texture2ddecoder.decode_bc1(data, w, h), np.uint8).reshape(h, w, 4)
    return bgra[..., 2::-1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", default=os.path.join(REPO, "specs", "n421jw.toml"))
    ap.add_argument("--overlay", default=os.environ.get("FCP_OVERLAY_DIR"))
    ap.add_argument("--mesh", default=os.environ.get("FCP_MESH_DIR", os.path.join(REPO, "work", "mesh")))
    ap.add_argument("--ref-ktx2", default=os.environ.get("FCP_REF_KTX2"))
    ap.add_argument("--installed", default=None)
    ap.add_argument("--out", default=os.path.join(REPO, "work", "regress"))
    ap.add_argument("--only", default="", help="comma-separated texture names")
    ap.add_argument("--reuse", action="store_true", help="compare existing build output, don't rebuild")
    ap.add_argument("--max-mean", type=float, default=0.5)
    ap.add_argument("--max-pct", type=float, default=0.1)
    a = ap.parse_args()

    comm = community_dir()
    if a.installed is None and comm:
        hits = glob.glob(os.path.join(comm, "*", "SimObjects", "Airplanes", "FNX_32X", "liveries", "*", "n421jw-exec"))
        a.installed = hits[0] if hits else None
    if a.ref_ktx2 is None and comm:
        hits = glob.glob(os.path.join(comm, "fnx-aircraft-319-liveries", "**", "A320_SHARKLETS_ALBD.PNG.KTX2"),
                         recursive=True)
        a.ref_ktx2 = hits[0] if hits else None
    for k in ("overlay", "installed", "ref_ktx2"):
        if not getattr(a, k) or not os.path.exists(getattr(a, k)):
            sys.exit(f"--{k.replace('_', '-')} not found: {getattr(a, k)!r}")
    os.environ["FCP_OVERLAY_DIR"], os.environ["FCP_MESH_DIR"], os.environ["FCP_REF_KTX2"] = a.overlay, a.mesh, a.ref_ktx2

    import build_textures as bt  # reads the FCP_* environment at import
    from livery_spec import load_spec
    spec = load_spec(a.spec)
    tex_dir = os.path.join(a.out, "texture")
    os.makedirs(tex_dir, exist_ok=True); os.makedirs(os.path.join(a.out, "preview"), exist_ok=True)
    names = a.only.split(",") if a.only else [t.name for t in spec.variant.textures]

    rows, ok = [], True
    for name in names:
        new = os.path.join(tex_dir, f"{name}.PNG.KTX2")
        old = os.path.join(a.installed, "texture", f"{name}.PNG.KTX2")
        if not (a.reuse and os.path.isfile(new)):
            bt.build(spec, name, tex_dir, 0)
        nb, ob = read_ktx2_bc1(new), read_ktx2_bc1(old)
        same_bytes = nb[3] == ob[3] and nb[1:3] == ob[1:3]
        if same_bytes:
            mean, mx, pct = 0.0, 0, 0.0
        else:
            n, o = decode(new).astype(np.int16), decode(old).astype(np.int16)
            d = np.abs(n - o).max(-1)
            mean, mx, pct = float(np.abs(n - o).mean()), int(d.max()), float((d > 8).mean() * 100)
            heat = np.clip(d * 16, 0, 255).astype(np.uint8)
            Image.fromarray(heat).resize((1024, 1024), Image.BOX).save(os.path.join(a.out, f"diff_{name}.png"))
        passed = mean <= a.max_mean and pct <= a.max_pct
        ok &= passed
        rows.append((name, nb[1], same_bytes, mean, mx, pct, passed))
        print(f"{name:24s} {nb[1]:5d}px  bytes {'identical' if same_bytes else 'differ   '}  "
              f"mean {mean:6.3f}  max {mx:3d}  >8: {pct:6.3f}%  {'PASS' if passed else 'FAIL'}", flush=True)

    with open(os.path.join(a.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(f"# N421JW regression ({time.strftime('%Y-%m-%d %H:%M')})\n\nspec `{os.path.relpath(a.spec, REPO)}` vs "
                f"installed `{a.installed}`\n\n| texture | size | bytes | mean abs diff | max | % texels > 8 | result |\n"
                "|---|---|---|---|---|---|---|\n")
        for name, w, same, mean, mx, pct, p in rows:
            f.write(f"| {name} | {w} | {'identical' if same else 'differ'} | {mean:.3f} | {mx} | {pct:.3f} | "
                    f"{'PASS' if p else 'FAIL'} |\n")
    print("REGRESSION", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
