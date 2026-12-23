"""Build final albedo textures:  final = paint * M + A  (kit weathering/details as affine overlay),
then encode BC1 and write MSFS 2024 KTX2 files matching Fenix's own livery textures.

python build_textures.py OUTDIR --spec specs/n421jw.toml [--overlay DIR] [--mesh DIR] [--preview N] [--only NAME,...]
(preview: also save downsampled PNGs of width N to OUTDIR/../preview)

The KTX2 header is taken from a Fenix livery texture on this machine (gotcha 3): --ref-ktx2 / FCP_REF_KTX2,
else work/ref/, else found in the Community folder and cached in work/ref/ktx2_header.bin. Never commit it.
"""
import argparse, glob, json, os, struct, sys, time
import numpy as np
from numba import njit
from PIL import Image
from scipy import ndimage

from livery_spec import load_spec

Image.MAX_IMAGE_PIXELS = None
MA = os.environ.get("FCP_OVERLAY_DIR", "work/overlay")  # output of psb_overlay.py
# Any BC1 (vkFormat 133) albedo KTX2 from the user's own Fenix install; its 320-byte header is reused.
# Never ship this file in the repo.
REF_KTX2 = os.environ.get("FCP_REF_KTX2", "")
REF_CACHE = os.path.join("work", "ref", "ktx2_header.bin")


def _header_ok(h):
    """A single-level BC1 KTX2 whose level 0 starts right after a 320-byte header (what Fenix ships)."""
    return (len(h) >= 320 and h[:12] == b"\xabKTX 20\xbb\r\n\x1a\n" and struct.unpack("<I", h[12:16])[0] == 133
            and struct.unpack("<I", h[40:44])[0] == 1 and struct.unpack("<Q", h[80:88])[0] == 320)


def ref_header():
    for p in (REF_KTX2, REF_CACHE, "work/ref/A320_SHARKLETS_ALBD.PNG.KTX2"):
        if p and os.path.isfile(p):
            h = open(p, "rb").read(320)
            if _header_ok(h):
                return h
            sys.exit(f"{p} is not a single-level BC1 KTX2 (gotcha 3)")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from make_package import community_dir
    com = community_dir()
    if com:
        pattern = os.path.join(com, "fnx-aircraft-*", "SimObjects", "Airplanes", "*", "liveries", "*", "*", "texture",
                               "*_ALBD.PNG.KTX2")
        for p in sorted(glob.glob(pattern)):
            h = open(p, "rb").read(320)
            if _header_ok(h):
                os.makedirs(os.path.dirname(REF_CACHE), exist_ok=True)
                open(REF_CACHE, "wb").write(h)
                print(f"KTX2 header taken from {p}")
                return h
    sys.exit("no reference KTX2 found: pass --ref-ktx2 <any Fenix *_ALBD.PNG.KTX2 from a downloaded Fenix livery>")

MESH = os.environ.get("FCP_MESH_DIR", "work/mesh")       # output of mesh_export.py (<type>/<part>.npz)

# overlay file names used before overlay.py existed (the original N421JW build); still accepted
LEGACY_OVERLAY = {"FUSE_1": ("fuse2", 1), "FUSE_2": ("fuse2", 2), "FUSE_3": ("fuse2", 3), "TAIL": ("tail", 1),
                  "IAE": ("iae", 1), "Sharklets": ("shark", 1), "STABS": ("stabs", 1)}


def overlay_paths(tex):
    new = [f"{MA}/{tex.name}_{k}.png" for k in "MA"]
    if all(os.path.isfile(p) for p in new):
        return new
    if tex.part in LEGACY_OVERLAY:
        prefix, tile = LEGACY_OVERLAY[tex.part]
        old = [f"{MA}/{prefix}_{k}_{tile}.png" for k in "MA"]
        if all(os.path.isfile(p) for p in old):
            return old
    raise FileNotFoundError(f"overlay for {tex.name} not found in {MA} (run scripts/overlay.py)")


def mesh_path(type_, part):
    for p in (f"{MESH}/{type_}/{part}.npz", f"{MESH}/{part}.npz"):
        if os.path.isfile(p):
            return p
    raise FileNotFoundError(f"mesh {type_}/{part}.npz not found under {MESH} (run scripts/mesh_export.py)")


def position_map(npz, R, grow=24, side=False):
    """Per-texel kit position (R, R, 3), coverage, grown coverage; with side=True also |normal.x| (R, R):
    how squarely each texel faces sideways, used to keep image decals off edges (gotcha 30)."""
    d = np.load(npz)
    pos = np.zeros((R, R, 3), np.float32)
    cov = np.zeros((R, R), np.bool_)
    _raster_pos(d["uv"].astype(np.float64), d["pos"].astype(np.float64), R, pos, cov)
    chans = [pos[..., k] for k in range(3)]
    if side:
        nx = np.zeros((R, R), np.float32)
        _raster_scalar(d["uv"].astype(np.float64), np.abs(d["nrm"][..., 0]).astype(np.float64), R, nx)
        chans.append(nx)
    # grow islands outward so the paint bleeds past UV seams (mip/bilinear safe)
    w = cov.astype(np.float32)
    for c in chans:
        c *= w
    for _ in range(grow // 2):
        wn = ndimage.uniform_filter(w, 3)
        fill = (w == 0) & (wn > 0)
        for c in chans:
            c[fill] = ndimage.uniform_filter(c, 3)[fill] / wn[fill]
        w[fill] = 1.0
    if side:
        return pos, cov, w > 0, chans[3]
    return pos, cov, w > 0


@njit(cache=True)
def _raster_scalar(uv, val, R, out):
    for t in range(uv.shape[0]):
        x0 = uv[t, 0, 0] * R; y0 = (1.0 - uv[t, 0, 1]) * R
        x1 = uv[t, 1, 0] * R; y1 = (1.0 - uv[t, 1, 1]) * R
        x2 = uv[t, 2, 0] * R; y2 = (1.0 - uv[t, 2, 1]) * R
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        minx = max(int(np.floor(min(x0, min(x1, x2)))), 0); maxx = min(int(np.ceil(max(x0, max(x1, x2)))), R - 1)
        miny = max(int(np.floor(min(y0, min(y1, y2)))), 0); maxy = min(int(np.ceil(max(y0, max(y1, y2)))), R - 1)
        for py in range(miny, maxy + 1):
            cy = py + 0.5
            for px in range(minx, maxx + 1):
                cx = px + 0.5
                a = ((y1 - y2) * (cx - x2) + (x2 - x1) * (cy - y2)) / den
                b = ((y2 - y0) * (cx - x2) + (x0 - x2) * (cy - y2)) / den
                c = 1.0 - a - b
                if a >= -1e-4 and b >= -1e-4 and c >= -1e-4:
                    out[py, px] = a * val[t, 0] + b * val[t, 1] + c * val[t, 2]


@njit(cache=True)
def _raster_pos(uv, pos, R, out_p, cov):
    for t in range(uv.shape[0]):
        x0 = uv[t, 0, 0] * R; y0 = (1.0 - uv[t, 0, 1]) * R
        x1 = uv[t, 1, 0] * R; y1 = (1.0 - uv[t, 1, 1]) * R
        x2 = uv[t, 2, 0] * R; y2 = (1.0 - uv[t, 2, 1]) * R
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        minx = max(int(np.floor(min(x0, min(x1, x2)))), 0); maxx = min(int(np.ceil(max(x0, max(x1, x2)))), R - 1)
        miny = max(int(np.floor(min(y0, min(y1, y2)))), 0); maxy = min(int(np.ceil(max(y0, max(y1, y2)))), R - 1)
        for py in range(miny, maxy + 1):
            cy = py + 0.5
            for px in range(minx, maxx + 1):
                cx = px + 0.5
                a = ((y1 - y2) * (cx - x2) + (x2 - x1) * (cy - y2)) / den
                b = ((y2 - y0) * (cx - x2) + (x0 - x2) * (cy - y2)) / den
                c = 1.0 - a - b
                if a >= -1e-4 and b >= -1e-4 and c >= -1e-4:
                    for k in range(3):
                        out_p[py, px, k] = a * pos[t, 0, k] + b * pos[t, 1, k] + c * pos[t, 2, k]
                    cov[py, px] = True


# ---------------- BC1 encoder ----------------------------------------------------
def _to565(c):
    c = np.clip(np.rint(c), 0, 255).astype(np.int32)
    return ((c[..., 0] >> 3) << 11) | ((c[..., 1] >> 2) << 5) | (c[..., 2] >> 3)


def _from565(v):
    r = (v >> 11) & 31; g = (v >> 5) & 63; b = v & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1).astype(np.float32)


def bc1_encode(img):
    """img uint8 (H,W,3), H,W multiples of 4 -> bytes (BC1, opaque 4-colour mode)."""
    H, W, _ = img.shape
    blk = img.reshape(H // 4, 4, W // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3).astype(np.float32)
    mean = blk.mean(1, keepdims=True)
    cen = blk - mean
    cov = np.einsum("nki,nkj->nij", cen, cen)
    v = np.ones((blk.shape[0], 3), np.float32)
    for _ in range(6):
        v = np.einsum("nij,nj->ni", cov, v)
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-8)
    proj = np.einsum("nki,ni->nk", cen, v)
    lo = mean[:, 0] + v * proj.min(1, keepdims=True)
    hi = mean[:, 0] + v * proj.max(1, keepdims=True)
    inset = (hi - lo) / 16.0
    lo, hi = lo + inset, hi - inset
    c0, c1 = _to565(hi), _to565(lo)
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    p0, p1 = _from565(c0), _from565(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)   # (N,4,3)
    d = ((blk[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)       # (N,16,4)
    idx = d.argmin(-1).astype(np.uint32)
    eq = c0 == c1
    idx[eq] = 0
    bits = np.zeros(blk.shape[0], np.uint32)
    for k in range(16):
        bits |= idx[:, k] << (2 * k)
    out = np.empty(blk.shape[0], dtype=[("c0", "<u2"), ("c1", "<u2"), ("bits", "<u4")])
    out["c0"], out["c1"], out["bits"] = c0, c1, bits
    return out.tobytes()


def write_ktx2(path, width, height, data):
    hdr = bytearray(ref_header())
    assert struct.unpack("<I", hdr[12:16])[0] == 133
    struct.pack_into("<II", hdr, 20, width, height)
    struct.pack_into("<QQQ", hdr, 80, 320, len(data), len(data))
    with open(path, "wb") as f:
        f.write(hdr); f.write(data)
    # sidecar like the SDK writes; SourceFileDate is a Windows FILETIME
    ft = int((time.time() + 11644473600) * 1e7)
    with open(path + ".json", "w") as f:
        json.dump({"Version": 2, "SourceFileDate": ft, "Flags": ["FL_BITMAP_COMPRESSION"]}, f, separators=(",", ":"))


def build(spec, name, outdir, preview):
    tex = {t.name: t for t in spec.variant.textures}[name]
    part, R = tex.part, tex.size
    t0 = time.time()
    pm, pa = overlay_paths(tex)
    M = np.asarray(Image.open(pm).convert("RGB"))
    A = np.asarray(Image.open(pa).convert("RGB"))
    mesh_pair = [p.replace(".png", "_mesh.png") for p in (pm, pa)] if tex.mesh_hide else None
    if mesh_pair and not all(os.path.isfile(p) for p in mesh_pair):
        raise FileNotFoundError(f"{tex.name} needs {mesh_pair} (overlay.py second pass, gotcha 26)")
    if M.shape[0] != R:
        M = np.asarray(Image.fromarray(M).resize((R, R), Image.LANCZOS))
        A = np.asarray(Image.fromarray(A).resize((R, R), Image.LANCZOS))
    if tex.flat:
        pos = None
    else:
        need_side = spec.has_decals(part)
        pm_ = position_map(mesh_path(spec.aircraft["type"], part), R, side=need_side)
        pos, cov, grown = pm_[:3]
        side = pm_[3] if need_side else None
        if mesh_pair:                       # under the mesh, use the overlay with mesh_hide layers hidden
            g = grown[..., None]
            M = np.where(g, np.asarray(Image.open(mesh_pair[0]).convert("RGB")), M)
            A = np.where(g, np.asarray(Image.open(mesh_pair[1]).convert("RGB")), A)
    final = np.empty((R, R, 3), np.uint8)
    band = 512
    data = bytearray()
    texel_m = 0.004 * 8192 / R
    for y0 in range(0, R, band):
        y1 = y0 + band
        if pos is None:
            paint = np.broadcast_to(spec.flat_color(part), (band, R, 3)).astype(np.float32)
        else:
            paint = spec.paint(part, pos[y0:y1], texel_m=texel_m,
                               side=None if side is None else side[y0:y1])
            paint[~grown[y0:y1]] = spec.base
        out = paint * (M[y0:y1] / 255.0) + A[y0:y1] / 255.0
        final[y0:y1] = (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
        data += bc1_encode(final[y0:y1])
    write_ktx2(f"{outdir}/{name}.PNG.KTX2", R, R, bytes(data))
    if preview:
        Image.fromarray(final).resize((preview, preview), Image.LANCZOS).save(f"{outdir}/../preview/{name}.png")
    print(f"{name}: {R}x{R} {len(data)/1e6:.1f}MB {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir"); ap.add_argument("--spec", required=True); ap.add_argument("--preview", type=int, default=0)
    ap.add_argument("--only", default="")
    ap.add_argument("--overlay", help="overlay folder from overlay.py (default FCP_OVERLAY_DIR or work/overlay)")
    ap.add_argument("--mesh", help="mesh folder from mesh_export.py (default FCP_MESH_DIR or work/mesh)")
    ap.add_argument("--ref-ktx2", help="a Fenix *_ALBD.PNG.KTX2 to copy the header from (default: found automatically)")
    a = ap.parse_args()
    MA = a.overlay or MA
    MESH = a.mesh or MESH
    REF_KTX2 = a.ref_ktx2 or REF_KTX2
    os.makedirs(a.outdir, exist_ok=True); os.makedirs(f"{a.outdir}/../preview", exist_ok=True)
    spec = load_spec(a.spec)
    names = a.only.split(",") if a.only else [t.name for t in spec.variant.textures]
    for n in names:
        build(spec, n, a.outdir, a.preview)
