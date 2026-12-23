"""Map a reference photo of an A320-family aircraft onto kit coordinates, so a livery seen in a photo can be
written as a design spec (references/photo-to-spec.md).

    # 1. calibrate: pixel positions of 2+ landmarks (see --list) -> calib.png / calib.json
    python scripts/photo_calibrate.py photo.jpg --type A320 --out work/photo/x \\
        --point nose=112,402 --point tail=1290,345 --point fin_top_le=1180,105

    # 2. reuse the calibration: read curves and colours off the photo
    python scripts/photo_calibrate.py photo.jpg --calib work/photo/x/calib.json \\
        --fit-bezier 300,410 520,402 800,380 1100,300      # -> bezier = [[y, z], ...] for the spec
        --trace 640,390                                     # -> [y, z] of single pixels
        --sample 700,300                                    # -> mean colour around a pixel, as #RRGGBB
        --zoom 10,24,2,10                                   # -> zoom_*.png: a metre box with a fine grid

calib.png draws the kit's side silhouette (red) and a metre grid (y every 1 m, z every 1 m; labels every
5 m) over the photo. Adjust the landmark pixels until the red outline sits on the aircraft, then read
positions off the grid or with --trace. Two landmarks fit a similarity (rotation, scale, shift), three an
affine, four or more a homography; near-side-on photos work best (gotcha 29).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from variants import FUSE_KIT, LANDMARKS, TYPES  # noqa: E402

REPO = os.path.dirname(HERE)
MESH = os.environ.get("FCP_MESH_DIR", os.path.join(REPO, "work", "mesh"))
RES = 0.02                                    # silhouette grid, metres per pixel


def _load(type_, part):
    for p in (os.path.join(MESH, type_, f"{part}.npz"), os.path.join(MESH, f"{part}.npz")):
        if os.path.isfile(p):
            return np.load(p)["pos"]
    return None


def mesh_triangles(type_, engine="IAE"):
    parts = [f"FUSE_{i}" for i in range(1, FUSE_KIT[type_][1] + 1)] + ["TAIL", engine]
    tris = {p: _load(type_, p) for p in parts}
    missing = [p for p, t in tris.items() if t is None and p != engine]
    if missing:
        sys.exit(f"mesh {type_}/{missing} not found under {MESH} (run scripts/mesh_export.py, SKILL.md step 0)")
    return {p: t for p, t in tris.items() if t is not None}


def landmarks(tris):
    """Named points [y, z] (kit metres) that are easy to find in a side-view photo."""
    fuse = np.concatenate([t.reshape(-1, 3) for p, t in tris.items() if p.startswith("FUSE")])
    tail = tris["TAIL"].reshape(-1, 3)
    tip = tail[tail[:, 2] > tail[:, 2].max() - 0.3]                  # the fin tip edge slopes up aft
    pts = {
        "nose": fuse[np.argmin(fuse[:, 1])][1:],                      # radome tip
        "tail": fuse[np.argmax(fuse[:, 1])][1:],                      # tail cone / APU exhaust tip
        "fin_top_le": tip[np.argmin(tip[:, 1])][1:],                  # fin tip, leading-edge corner
        "fin_top_te": tip[np.argmax(tip[:, 1])][1:],                  # fin tip, trailing-edge corner
        "fin_top": tail[np.argmax(tail[:, 2])][1:],                   # highest point of the fin
    }
    cr = fuse[np.abs(fuse[:, 0]) < 0.05]                               # crown/belly centreline
    for name, y in (("crown_at_fin_le", None), ("belly_at_wing_le", -1.45)):
        if y is None:                                                  # where the fin LE meets the crown
            le = tail[np.abs(tail[:, 0]) < 0.05]
            le = le[le[:, 2] < le[:, 2].min() + 0.3]
            y = le[:, 1].min()
        near = cr[np.abs(cr[:, 1] - y) < 0.15]
        z = near[:, 2].max() if name.startswith("crown") else near[:, 2].min()
        pts[name] = np.array([y, z])
    return {k: np.asarray(v, float) for k, v in pts.items()}


# ---- transform: kit [y, z] -> photo pixel ---------------------------------------------------------------
def fit(src, dst, reflect, projective=False):
    """src (n, 2) kit metres, dst (n, 2) pixels -> 3x3 H with dst ~ H @ [y, z, 1].

    2 points: similarity. 3+: least-squares affine (a side-on photo's perspective is small, and landmarks on
    an airliner are nearly collinear, which makes a homography unstable). `projective` with 5+ well-spread
    points fits a homography instead."""
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    n = len(src)
    if n == 2:                                    # similarity; reflection decided by which way the nose points
        s = src[:, 0] * (-1 if reflect else 1) + 1j * src[:, 1]
        d = dst[:, 0] - 1j * dst[:, 1]           # pixel rows grow downwards
        a = (d[1] - d[0]) / (s[1] - s[0]); b = d[0] - a * s[0]
        F = np.diag([-1.0 if reflect else 1.0, 1.0, 1.0])
        S = np.array([[a.real, -a.imag, b.real], [a.imag, a.real, b.imag], [0, 0, 1]])
        return np.diag([1.0, -1.0, 1.0]) @ S @ F
    if not projective or n < 5:                   # affine, least squares
        A = np.c_[src, np.ones(n)]
        M = np.linalg.lstsq(A, dst, rcond=None)[0].T
        return np.vstack([M, [0, 0, 1]])
    rows = []                                     # homography, least squares (DLT)
    for (y, z), (u, v) in zip(src, dst):
        rows.append([y, z, 1, 0, 0, 0, -u * y, -u * z, -u])
        rows.append([0, 0, 0, y, z, 1, -v * y, -v * z, -v])
    H = np.linalg.svd(np.array(rows))[2][-1].reshape(3, 3)
    return H / H[2, 2]


def apply(H, pts):
    p = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ H.T
    return p[:, :2] / p[:, 2:3]


def to_kit(H, px):
    return apply(np.linalg.inv(H), px)


# ---- drawing ------------------------------------------------------------------------------------------
def silhouette(tris):
    """Side-view mask of the kit mesh on a RES grid; returns (mask, y0, z_top)."""
    allp = np.concatenate([t.reshape(-1, 3) for t in tris.values()])
    y0, y1 = allp[:, 1].min() - 0.5, allp[:, 1].max() + 0.5
    z0, z1 = allp[:, 2].min() - 0.5, allp[:, 2].max() + 0.5
    W, Hh = int((y1 - y0) / RES) + 1, int((z1 - z0) / RES) + 1
    img = Image.new("L", (W, Hh), 0)
    d = ImageDraw.Draw(img)
    for t in tris.values():
        uv = np.stack([(t[..., 1] - y0) / RES, (z1 - t[..., 2]) / RES], -1)
        for tri in uv:
            d.polygon([tuple(p) for p in tri], fill=255)
    return ndimage.binary_fill_holes(np.asarray(img) > 0), y0, z1   # windows are holes in the kit mesh


def outline_on_photo(H, shape, mask, y0, z1):
    h, w = shape
    vv, uu = np.mgrid[0:h, 0:w]
    k = to_kit(H, np.stack([uu.ravel() + 0.5, vv.ravel() + 0.5], 1))
    c = ((k[:, 0] - y0) / RES).astype(int); r = ((z1 - k[:, 1]) / RES).astype(int)
    ok = (c >= 0) & (c < mask.shape[1]) & (r >= 0) & (r < mask.shape[0])
    m = np.zeros(h * w, bool); m[ok] = mask[r[ok], c[ok]]
    m = m.reshape(h, w)
    edge = m & ~ndimage.binary_erosion(m)
    return ndimage.binary_dilation(edge, iterations=max(1, round(max(h, w) / 1500)))


def _font(px):
    for f in (os.path.join(REPO, "fonts", "DejaVuSans-Bold.ttf"),):
        if os.path.isfile(f):
            return ImageFont.truetype(f, px)
    return ImageFont.load_default()


def draw_grid(img, H, ybox, zbox, step, label_every, labels=True):
    d = ImageDraw.Draw(img, "RGBA")
    font = _font(max(12, img.width // 90))
    lw = max(1, img.width // 1600)
    for y in np.arange(np.ceil(ybox[0] / step) * step, ybox[1] + 1e-6, step):
        a, b = apply(H, [[y, zbox[0]], [y, zbox[1]]])
        major = abs(y / label_every - round(y / label_every)) < 1e-6
        d.line([tuple(a), tuple(b)], fill=(0, 220, 255, 170 if major else 70), width=lw * (2 if major else 1))
        if labels and major:
            d.text(tuple(b + [0, -4]), f"y{y:g}", fill=(0, 220, 255, 255), font=font, anchor="mb")
    for z in np.arange(np.ceil(zbox[0] / step) * step, zbox[1] + 1e-6, step):
        a, b = apply(H, [[ybox[0], z], [ybox[1], z]])
        major = abs(z / label_every - round(z / label_every)) < 1e-6 or step >= 1
        d.line([tuple(a), tuple(b)], fill=(255, 220, 0, 150 if major else 60), width=lw)
        if labels and major:
            d.text(tuple(a + [-4, 0]), f"z{z:g}", fill=(255, 220, 0, 255), font=font, anchor="rm")


# ---- curve fitting --------------------------------------------------------------------------------------
def _cubic(ctrl, t):
    t = np.asarray(t, float)[:, None]
    return ((1 - t) ** 3) * ctrl[0] + 3 * ((1 - t) ** 2) * t * ctrl[1] + 3 * (1 - t) * t ** 2 * ctrl[2] + t ** 3 * ctrl[3]


def fit_bezier(pts, iters=12):
    """Least-squares cubic Bezier through traced points with the ends fixed. Starts from chord-length
    parameters and re-projects each point onto the curve a few times. Returns (control points, max deviation m)."""
    p = np.asarray(pts, float)
    if len(p) < 3:
        sys.exit("--fit-bezier needs at least 3 points along the edge")
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    t /= t[-1]
    tt = np.linspace(0, 1, 2001)
    for _ in range(iters):
        b1, b2 = 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2
        rhs = p - np.outer((1 - t) ** 3, p[0]) - np.outer(t ** 3, p[-1])
        c = np.linalg.lstsq(np.c_[b1, b2], rhs, rcond=None)[0]
        ctrl = np.array([p[0], c[0], c[1], p[-1]])
        curve = _cubic(ctrl, tt)
        d = np.linalg.norm(curve[None] - p[:, None], axis=2)
        t = tt[d.argmin(1)]; t[0], t[-1] = 0.0, 1.0
    return ctrl, float(d.min(1).max())


def _hexrgb(c):
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], np.float32)


def trace_boundary(photo, H, upper, lower, yr, zr, step=0.25, run=5):
    """Top edge of the `lower`-coloured region that fills the bottom of the window zr, at each station in yr.

    Samples go up from zr[0] (which must lie inside the lower colour; stations where it doesn't, e.g. behind an
    engine, are skipped) until `run` samples in a row (1 cm apart) are nearer to `upper`. Starting from the
    bottom keeps unrelated dark details above the edge (windows, doors) out of the trace. Returns [y, z] points."""
    arr = np.asarray(photo, np.float32)
    A, B = _hexrgb(upper), _hexrgb(lower)
    zs = np.arange(zr[0], zr[1], 0.01)
    pts = []
    for y in np.arange(yr[0], yr[1] + 1e-6, step):
        px = apply(H, np.c_[np.full_like(zs, y), zs])
        u, v = px[:, 0].round().astype(int), px[:, 1].round().astype(int)
        ok = (u >= 0) & (u < arr.shape[1]) & (v >= 0) & (v < arr.shape[0])
        if not ok[:run].all():
            continue
        col = np.zeros((len(zs), 3), np.float32); col[ok] = arr[v[ok], u[ok]]
        is_up = np.linalg.norm(col - A, axis=1) < np.linalg.norm(col - B, axis=1)
        if is_up[:run].any():
            continue                                   # bottom of the window isn't the lower colour here
        for i in range(run, len(zs) - run):
            if is_up[i:i + run].all() and ok[i:i + run].all():
                pts.append([y, zs[i] - 0.005]); break
    return np.array(pts)


def robust_bezier(pts):
    """Fit, drop points more than 3 MADs off (occlusions, reflections), refit."""
    ctrl, _ = fit_bezier(pts)
    for _ in range(2):
        curve = _cubic(ctrl, np.linspace(0, 1, 800))
        d = np.array([np.min(np.linalg.norm(curve - q, axis=1)) for q in pts])
        keep = d <= max(0.03, 3 * np.median(np.abs(d - np.median(d))) / 0.6745 + np.median(d))
        if keep.all() or keep.sum() < 4:
            break
        pts = pts[keep]
        ctrl, _ = fit_bezier(pts)
    return ctrl, fit_bezier(pts)[1], pts


def _pairs(vals):
    out = []
    for v in vals:
        a, b = v.split(",")
        out.append((float(a), float(b)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo")
    ap.add_argument("--type", choices=TYPES)
    ap.add_argument("--engine", default="IAE", choices=("IAE", "CFM"), help="nacelle drawn in the outline")
    ap.add_argument("--point", action="append", default=[], metavar="NAME=PX,PY")
    ap.add_argument("--calib", help="reuse a calib.json instead of --point")
    ap.add_argument("--out", default=None, help="folder for calib.png / calib.json / zoom_*.png")
    ap.add_argument("--projective", action="store_true", help="homography (5+ spread-out landmarks)")
    ap.add_argument("--list", action="store_true", help="print the landmark names and their kit coordinates")
    ap.add_argument("--trace", nargs="+", default=[], metavar="PX,PY")
    ap.add_argument("--fit-bezier", nargs="+", default=[], metavar="PX,PY")
    ap.add_argument("--sample", nargs="+", default=[], metavar="PX,PY")
    ap.add_argument("--zoom", action="append", default=[], metavar="Y0,Y1,Z0,Z1")
    ap.add_argument("--boundary", nargs=4, action="append", default=[], metavar=("UPPER", "LOWER", "Y0,Y1", "Z0,Z1"),
                    help="trace the top edge of the LOWER-coloured region (#RRGGBB) under UPPER, stations Y0..Y1; "
                         "Z0 must lie inside the LOWER colour, Z1 above the edge")
    a = ap.parse_args()

    photo = Image.open(a.photo).convert("RGB")
    out = a.out or (os.path.dirname(os.path.abspath(a.calib)) if a.calib else "work/photo")
    os.makedirs(out, exist_ok=True)

    if a.calib:
        c = json.load(open(a.calib))
        H, type_, engine = np.array(c["H"]), c["type"], c.get("engine", a.engine)
    else:
        if not a.type:
            ap.error("--type is required without --calib")
        type_, engine = a.type, a.engine
    tris = mesh_triangles(type_, engine)
    lm = landmarks(tris)
    if a.list:
        for k, v in lm.items():
            print(f"{k:18s} y={v[0]:7.2f}  z={v[1]:6.2f}")
        return

    if not a.calib:
        pts = {}
        for p in a.point:
            name, xy = p.split("=")
            if name not in lm:
                ap.error(f"unknown landmark {name!r}; known: {', '.join(lm)}")
            pts[name] = tuple(float(v) for v in xy.split(","))
        if len(pts) < 2:
            ap.error("give at least two --point landmarks (nose and fin_top_le are the most precise)")
        if "fin_top_le" not in pts:
            print("note: fin_top_le pins the vertical scale far better than the blunt tail cone (gotcha 29)")
        names = list(pts)
        src, dst = [lm[n] for n in names], [pts[n] for n in names]
        reflect = False
        if "nose" in pts and "tail" in pts:
            reflect = pts["nose"][0] > pts["tail"][0]            # nose on the right: starboard-side photo
        H = fit(src, dst, reflect, a.projective)
        res = np.linalg.norm(apply(H, src) - np.array(dst), axis=1)
        side = "starboard (nose right)" if reflect or (H[0, 0] < 0) else "port (nose left)"
        L = np.linalg.norm(np.subtract(*apply(H, [lm["nose"], lm["tail"]])))
        print(f"fit: {len(pts)} landmarks, {side}, residual max {res.max():.1f} px ({100 * res.max() / L:.2f}% of length)")
        json.dump({"type": type_, "engine": engine, "photo": os.path.abspath(a.photo), "points": pts,
                   "H": H.tolist()}, open(os.path.join(out, "calib.json"), "w"), indent=1)

        mask, y0, z1 = silhouette(tris)
        img = photo.copy()
        lm_px = apply(H, list(lm.values()))
        draw_grid(img, H, (np.floor(lm["nose"][0]) - 1, np.ceil(lm["tail"][0]) + 1), (-3, 13), 1, 5)
        arr = np.asarray(img).copy()
        arr[outline_on_photo(H, arr.shape[:2], mask, y0, z1)] = (255, 30, 30)
        img = Image.fromarray(arr)
        d = ImageDraw.Draw(img)
        r = max(4, img.width // 300)
        for (u, v), n in zip(lm_px, lm):
            d.ellipse([u - r, v - r, u + r, v + r], outline=(255, 0, 255), width=2)
        img.save(os.path.join(out, "calib.png"))
        print(f"wrote {out}/calib.png and calib.json - check the red outline sits on the aircraft")

    for p in _pairs(a.trace):
        y, z = to_kit(H, [p])[0]
        print(f"trace {p[0]:g},{p[1]:g} -> [{y:.2f}, {z:.2f}]")
    if a.fit_bezier:
        k = to_kit(H, _pairs(a.fit_bezier))
        ctrl, err = fit_bezier(k)
        print("bezier = [" + ", ".join(f"[{y:.2f}, {z:.2f}]" for y, z in ctrl) + f"]   # max deviation {err:.3f} m")
    if a.sample:
        arr = np.asarray(photo, np.float32)
        r = max(2, photo.width // 400)
        for (u, v) in _pairs(a.sample):
            u, v = int(u), int(v)
            patch = arr[max(0, v - r):v + r + 1, max(0, u - r):u + r + 1].reshape(-1, 3)
            med = np.median(patch, 0)
            y, z = to_kit(H, [(u, v)])[0]
            print(f"sample {u},{v} [{y:.2f}, {z:.2f}] -> #{int(med[0]):02X}{int(med[1]):02X}{int(med[2]):02X}"
                  f"  (spread {patch.std(0).mean():.0f})")
    for i, (up, lo, yr, zr) in enumerate(a.boundary):
        yr = tuple(float(v) for v in yr.split(",")); zr = tuple(float(v) for v in zr.split(","))
        pts = trace_boundary(photo, H, up, lo, yr, zr)
        if len(pts) < 4:
            print(f"boundary {up}/{lo}: only {len(pts)} stations found - widen the ranges or check the colours")
            continue
        ctrl, err, used = robust_bezier(pts)
        print(f"boundary {up}/{lo}: {len(used)}/{len(pts)} stations used")
        print("  bezier = [" + ", ".join(f"[{y:.2f}, {z:.2f}]" for y, z in ctrl) + f"]   # max deviation {err:.3f} m")
        img = photo.copy(); d = ImageDraw.Draw(img)
        curve = _cubic(ctrl, np.linspace(0, 1, 200))
        d.line([tuple(p) for p in apply(H, curve)], fill=(255, 0, 255), width=max(2, img.width // 700))
        r = max(2, img.width // 500)
        for p, kept in zip(apply(H, pts), [any((q == u).all() for u in used) for q in pts]):
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], outline=(0, 255, 0) if kept else (255, 0, 0))
        name = os.path.join(out, f"boundary_{i + 1}.png"); img.save(name)
        print(f"  wrote {name} (green = stations used, red = dropped, magenta = fitted curve)")
    for zb in a.zoom:
        y0z, y1z, z0z, z1z = (float(v) for v in zb.split(","))
        corners = apply(H, [[y0z, z0z], [y0z, z1z], [y1z, z0z], [y1z, z1z]])
        lo, hi = corners.min(0) - 10, corners.max(0) + 10
        crop = photo.crop((int(max(0, lo[0])), int(max(0, lo[1])), int(min(photo.width, hi[0])),
                           int(min(photo.height, hi[1]))))
        f = max(1, int(1200 / max(crop.width, 1)))
        Hz = np.diag([f, f, 1.0]) @ np.array([[1, 0, -max(0, lo[0])], [0, 1, -max(0, lo[1])], [0, 0, 1]]) @ H
        crop = crop.resize((crop.width * f, crop.height * f), Image.LANCZOS)
        step = 0.25 if max(y1z - y0z, z1z - z0z) <= 6 else 0.5
        draw_grid(crop, Hz, (y0z, y1z), (z0z, z1z), step, 1)
        name = os.path.join(out, f"zoom_{y0z:g}_{y1z:g}_{z0z:g}_{z1z:g}.png")
        crop.save(name)
        print(f"wrote {name} (grid every {step} m, labels every 1 m; pixel = zoom px / {f} + offset)")


if __name__ == "__main__":
    main()
