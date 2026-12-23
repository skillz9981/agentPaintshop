#!/usr/bin/env python3
"""Stream-composite a Photoshop PSD/PSB paint kit and extract an affine "overlay" for one layer.

Every blend op used in the Fenix kits (normal, multiply, screen, linear dodge, isolated
groups, clipping, layer masks) is affine in the colour of the layer underneath, so the
final albedo can be written as   final = paint * M + A   per pixel and channel, where
`paint` is whatever we put in place of the kit's base paint layer.  We get A by
compositing with the base layer filled black and M + A by filling it white.

Usage:
  psb_overlay.py FILE --base IDX --out PREFIX [--tiles N] [--strip 256] [--scale S] [--skip IDX,...]
Outputs PREFIX_M_<t>.png and PREFIX_A_<t>.png (8-bit RGB) for each horizontal tile t.
"""
import argparse, struct, sys, time
import numpy as np
from PIL import Image
from psd_tools.compression import _rle

LONG_KEYS = {b"LMsk", b"Lr16", b"Lr32", b"Layr", b"Mt16", b"Mt32", b"Mtrn",
             b"Alph", b"FMsk", b"lnk2", b"FEid", b"FXid", b"PxSD"}


def rd(f, fmt):
    return struct.unpack(">" + fmt, f.read(struct.calcsize(">" + fmt)))


class Layer:
    pass


def parse(path):
    f = open(path, "rb")
    sig, ver = rd(f, "4sH"); assert sig == b"8BPS"
    psb = ver == 2
    f.read(6)
    nch, H, W, depth, mode = rd(f, "HIIHH")
    assert depth == 8 and mode == 3, (depth, mode)
    L = (lambda: rd(f, "Q")[0]) if psb else (lambda: rd(f, "I")[0])
    f.seek(rd(f, "I")[0], 1); f.seek(rd(f, "I")[0], 1)
    L(); L()
    count = abs(rd(f, "h")[0])
    layers = []
    for i in range(count):
        ly = Layer(); ly.idx = i
        ly.top, ly.left, ly.bottom, ly.right = rd(f, "iiii")
        nc = rd(f, "H")[0]
        ly.chans = [(rd(f, "h")[0], L()) for _ in range(nc)]
        _, bkey, ly.opacity, ly.clip, flags, _ = rd(f, "4s4sBBBB")
        ly.blend = bkey.decode(); ly.hidden = bool(flags & 2)
        extra = rd(f, "I")[0]; ex_end = f.tell() + extra
        mlen = rd(f, "I")[0]; mstart = f.tell()
        ly.mask = None
        if mlen >= 20:
            t, l, b, r = rd(f, "iiii"); dflt, mflags = rd(f, "BB")
            ly.mask = dict(top=t, left=l, bottom=b, right=r, default=dflt, disabled=bool(mflags & 2))
        f.seek(mstart + mlen)
        blen = rd(f, "I")[0]
        ly.blend_if = f.read(blen)            # "Blend If" ranges: gray (src, dst), then per channel
        nlen = rd(f, "B")[0]; ly.name = f.read(nlen).decode("latin-1")
        f.seek((4 - (nlen + 1) % 4) % 4, 1)
        ly.section = None; ly.sec_blend = None; ly.adjust = False; ly.fill = 255
        while f.tell() < ex_end:
            _, key = rd(f, "4s4s")
            ln = L() if (psb and key in LONG_KEYS) else rd(f, "I")[0]
            ds = f.tell()
            if key == b"iOpa":                    # fill opacity (multiplies the layer's own pixels)
                ly.fill = rd(f, "B")[0]
            elif key == b"luni":
                n = rd(f, "I")[0]; ly.name = f.read(n * 2).decode("utf-16-be").rstrip("\x00")
            elif key in (b"lsct", b"lsdk"):
                ly.section = rd(f, "I")[0]
                if ln >= 12:
                    rd(f, "4s"); ly.sec_blend = rd(f, "4s")[0].decode()
            elif key in (b"curv", b"levl", b"hue2", b"hue ", b"brit", b"blnc", b"selc", b"mixr",
                         b"nvrt", b"post", b"thrs", b"grdm", b"expA", b"vibA", b"phfl", b"clrL", b"brit"):
                ly.adjust = True
            f.seek(ds + ln)
        f.seek(ex_end)
        layers.append(ly)
    pos = f.tell()
    for ly in layers:
        ly.offs = {}
        for cid, clen in ly.chans:
            ly.offs[cid] = (pos, clen); pos += clen
    return dict(f=f, psb=psb, W=W, H=H, layers=layers)


def build_tree(layers):
    """File order is bottom->top. A group's END marker (section 3) sits below its children,
    and its header (section 1/2) above. Returns list of nodes bottom->top."""
    root = []; stack = [root]; headers = []
    for ly in layers:
        if ly.section == 3:
            new = []; stack[-1].append(("group_pending", new)); stack.append(new)
        elif ly.section in (1, 2):
            children = stack.pop()
            parent = stack[-1]
            assert parent[-1][0] == "group_pending"
            parent[-1] = ("group", ly, children)
        else:
            stack[-1].append(("layer", ly))
    return root


def layer_paths(layers):
    """{layer idx: "Group/Sub/Layer name"} for every non-divider layer, groups included."""
    paths = {}

    def walk(nodes, prefix):
        for n in nodes:
            if n[0] == "layer":
                paths[n[1].idx] = prefix + n[1].name
            else:
                paths[n[1].idx] = prefix + n[1].name
                walk(n[2], prefix + n[1].name + "/")
    walk(build_tree(layers), "")
    return paths


def resolve_layer(P, ref):
    """Layer index from an int, a digit string, or a group path ("albedo 8192/Livery/Base")."""
    if isinstance(ref, int) or str(ref).isdigit():
        return int(ref)
    paths = layer_paths(P["layers"])
    if "#" in ref:                       # "Base#0": a duplicated path pinned to its index (checked)
        ref, idx = ref.rsplit("#", 1)
        if paths.get(int(idx)) != ref:
            raise KeyError(f"layer #{idx} is {paths.get(int(idx))!r}, not {ref!r}")
        return int(idx)
    hits = [i for i, p in paths.items() if p == ref]
    if len(hits) == 1:
        return hits[0]
    name = ref.rsplit("/", 1)[-1]
    near = [p for p in paths.values() if p.rsplit("/", 1)[-1] == name]
    raise KeyError(f"layer path {ref!r} {'is ambiguous' if hits else 'not found'}; layers named {name!r}: {near}")


class ChannelReader:
    """Random row access to one RLE/raw channel."""
    def __init__(self, f, psb, off, clen, width, height):
        self.f, self.width, self.height = f, width, height
        f.seek(off); self.comp = rd(f, "H")[0]
        if self.comp == 1:
            fmt = "I" if psb else "H"
            counts = np.array(rd(f, f"{height}{fmt}"), np.int64)
            self.base = f.tell()
            self.starts = np.concatenate([[0], np.cumsum(counts)])
        elif self.comp == 0:
            self.base = f.tell()
        else:
            raise NotImplementedError(f"compression {self.comp}")

    def rows(self, r0, r1):
        """Decode rows [r0, r1) (layer-local), returns uint8 (r1-r0, width)."""
        out = np.empty((r1 - r0, self.width), np.uint8)
        if self.comp == 0:
            self.f.seek(self.base + r0 * self.width)
            out[:] = np.frombuffer(self.f.read((r1 - r0) * self.width), np.uint8).reshape(r1 - r0, -1)
            return out
        a, b = int(self.starts[r0]), int(self.starts[r1])
        self.f.seek(self.base + a); buf = self.f.read(b - a)
        for k in range(r1 - r0):
            s = int(self.starts[r0 + k]) - a; e = int(self.starts[r0 + k + 1]) - a
            out[k] = np.frombuffer(_rle.decode(buf[s:e], self.width), np.uint8)
        return out


class Ctx:
    def __init__(self, P, base_idx, scale):
        self.P, self.base_idx, self.scale = P, base_idx, scale
        self.readers = {}
        self.unknown = set()

    def reader(self, ly, cid):
        key = (ly.idx, cid)
        if key not in self.readers:
            if cid == -2:
                m = ly.mask
                w, h = m["right"] - m["left"], m["bottom"] - m["top"]
            else:
                w, h = ly.right - ly.left, ly.bottom - ly.top
            off, clen = ly.offs[cid]
            self.readers[key] = ChannelReader(self.P["f"], self.P["psb"], off, clen, w, h)
        return self.readers[key]

    def layer_rgba(self, ly, y0, y1):
        """Return (rgb float32 (h,W,3), alpha float32 (h,W)) for canvas rows [y0,y1) (scaled canvas coords)."""
        s = self.scale; W = self.P["W"] // s; h = y1 - y0
        rgb = np.zeros((h, W, 3), np.float32); alpha = np.zeros((h, W), np.float32)
        lw, lh = ly.right - ly.left, ly.bottom - ly.top
        if lw <= 0 or lh <= 0:
            return rgb, alpha
        # canvas rows (full-res) needed
        Y0, Y1 = y0 * s, y1 * s
        a0, a1 = max(Y0, ly.top), min(Y1, ly.bottom)
        if a1 <= a0:
            return rgb, alpha
        r0, r1 = a0 - ly.top, a1 - ly.top
        planes = {}
        for cid in (0, 1, 2, -1):
            if cid in ly.offs:
                planes[cid] = self.reader(ly, cid).rows(r0, r1)
        x0c = max(ly.left, 0); x1c = min(ly.right, self.P["W"])
        sl = slice(x0c - ly.left, x1c - ly.left)
        rows_sel = slice((-(a0 - Y0)) % s, None, s)  # pick rows aligned to the scaled grid
        oy = (a0 + ((-(a0 - Y0)) % s) - Y0) // s
        cols_off = (-x0c) % s
        def prep(p):
            p = p[rows_sel, sl][:, cols_off::s]
            return p
        ox = (x0c + cols_off) // s
        for i, cid in enumerate((0, 1, 2)):
            if cid in planes:
                p = prep(planes[cid]); rgb[oy:oy + p.shape[0], ox:ox + p.shape[1], i] = p / 255.0
        if -1 in planes:
            p = prep(planes[-1]); alpha[oy:oy + p.shape[0], ox:ox + p.shape[1]] = p / 255.0
        else:
            p = prep(planes[0]); alpha[oy:oy + p.shape[0], ox:ox + p.shape[1]] = 1.0
        # layer mask
        m = ly.mask
        if m is not None and not m["disabled"] and -2 in ly.offs:
            mask = np.full((h, W), m["default"] / 255.0, np.float32)
            mw, mh = m["right"] - m["left"], m["bottom"] - m["top"]
            b0, b1 = max(Y0, m["top"]), min(Y1, m["bottom"])
            if mw > 0 and mh > 0 and b1 > b0:
                mp = self.reader(ly, -2).rows(b0 - m["top"], b1 - m["top"])
                mx0 = max(m["left"], 0); mx1 = min(m["right"], self.P["W"])
                mp = mp[(-(b0 - Y0)) % s::s, mx0 - m["left"]:mx1 - m["left"]][:, (-mx0) % s::s]
                my = (b0 + ((-(b0 - Y0)) % s) - Y0) // s; mx = (mx0 + ((-mx0) % s)) // s
                mask[my:my + mp.shape[0], mx:mx + mp.shape[1]] = mp / 255.0
            alpha *= mask
        return rgb, alpha


def blend_fn(mode, b, c):
    if mode == "norm": return c
    if mode == "mul ": return b * c
    if mode == "scrn": return 1 - (1 - b) * (1 - c)
    if mode == "lddg": return np.minimum(b + c, 1)
    if mode == "over": return np.where(b < 0.5, 2 * b * c, 1 - 2 * (1 - b) * (1 - c))
    if mode == "sLit": return np.where(c < 0.5, b - (1 - 2 * c) * b * (1 - b), b + (2 * c - 1) * (np.sqrt(b) - b))
    if mode == "dark": return np.minimum(b, c)
    if mode == "lite": return np.maximum(b, c)
    return None


def apply(ctx, mode, B, Ba, c, a):
    """Composite colour c with coverage a onto backdrop B (colour) with backdrop alpha Ba (W3C formula)."""
    f = blend_fn(mode, B, c)
    if f is None:
        ctx.unknown.add(mode); f = c
    cs = (1 - Ba[..., None]) * c + Ba[..., None] * f
    out_a = a + Ba * (1 - a)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = (cs * a[..., None] + B * Ba[..., None] * (1 - a[..., None])) / np.maximum(out_a, 1e-6)[..., None]
    return out, out_a


def composite(ctx, nodes, B, Ba, y0, y1):
    """B: list of backdrops (one per substitution value), Ba: shared alpha."""
    clip_base_alpha = None
    for node in nodes:
        if node[0] == "layer":
            ly = node[1]
            if ly.hidden or ly.adjust:
                continue
            if ly.idx == ctx.base_idx:
                _, a = ctx.layer_rgba(ly, y0, y1)
                a = a * ly.opacity / 255.0
                newB = []
                for k, v in enumerate(ctx.values):
                    c = np.full(B[k].shape, v, np.float32)
                    nb, na = apply(ctx, ly.blend, B[k], Ba, c, a)
                    newB.append(nb)
                B, Ba = newB, na
                clip_base_alpha = a
                continue
            c, a = ctx.layer_rgba(ly, y0, y1)
            a = a * ly.opacity / 255.0
            if ly.clip and clip_base_alpha is not None:
                a = a * clip_base_alpha
            elif not ly.clip:
                clip_base_alpha = a
            res = [apply(ctx, ly.blend, B[k], Ba, c, a) for k in range(len(B))]
            B = [r[0] for r in res]; Ba = res[0][1]
        else:
            _, g, children = node
            if g.hidden:
                continue
            mode = g.sec_blend or g.blend
            op = g.opacity / 255.0
            if mode == "pass" and op >= 0.999:
                B, Ba = composite(ctx, children, B, Ba, y0, y1)
            elif mode == "pass":
                # pass-through group at reduced opacity: blend the children straight onto the backdrop,
                # then fade the result back towards the backdrop (NOT an isolated normal group, which
                # would turn multiply layers into a light veil: A320 kit "Aero Main", gotcha 21)
                B2, Ba2 = composite(ctx, children, B, Ba, y0, y1)
                B = [b + (b2 - b) * op for b, b2 in zip(B, B2)]
                Ba = Ba + (Ba2 - Ba) * op
            else:
                h, W = Ba.shape
                Gc = [np.zeros((h, W, 3), np.float32)]
                Ga = np.zeros((h, W), np.float32)
                # isolated: base substitution inside an isolated group would need per-value
                # groups; the kits keep the base layer outside such groups.
                save = ctx.values; ctx.values = [save[0]]
                Gc, Ga = composite(ctx, children, Gc, Ga, y0, y1)
                ctx.values = save
                gm = "norm" if mode == "pass" else mode
                res = [apply(ctx, gm, B[k], Ba, Gc[0], Ga * op) for k in range(len(B))]
                B = [r[0] for r in res]; Ba = res[0][1]
            clip_base_alpha = None
    return B, Ba


def contains_base(node, base_idx):
    if node[0] == "layer":
        return node[1].idx == base_idx
    return any(contains_base(n, base_idx) for n in node[2])


def _prepare(file, base, skip, pass_groups=()):
    P = parse(file)
    base = resolve_layer(P, base)
    skip = {resolve_layer(P, x) for x in skip}
    for ly in P["layers"]:
        if ly.idx in skip: ly.hidden = True
        if ly.idx in pass_groups: ly.sec_blend = "pass"
    tree = build_tree(P["layers"])

    def force(nodes):   # groups holding the base layer must be pass-through for the affine trick
        for n in nodes:
            if n[0] == "group" and contains_base(n, base):
                n[1].sec_blend = "pass"; force(n[2])
    force(tree)
    return P, tree, base


def _rows(file, base, skip, out, ra, rb, strip, scale=1, pass_groups=()):
    """Composite scaled rows [ra, rb) into the existing out_M.npy / out_A.npy memmaps."""
    P, tree, base = _prepare(file, base, skip, pass_groups)
    ctx = Ctx(P, base, scale); ctx.values = [0.0, 1.0]
    W = P["W"] // scale
    M = np.load(out + "_M.npy", mmap_mode="r+"); A = np.load(out + "_A.npy", mmap_mode="r+")
    for y0 in range(ra, rb, strip):
        y1 = min(rb, y0 + strip)
        B = [np.zeros((y1 - y0, W, 3), np.float32) for _ in range(2)]
        Ba = np.zeros((y1 - y0, W), np.float32)
        B, Ba = composite(ctx, tree, B, Ba, y0, y1)
        a_ = np.clip(B[0], 0, 1); m_ = np.clip(B[1] - B[0], 0, 1)
        A[y0:y1] = (a_ * 255 + 0.5).astype(np.uint8); M[y0:y1] = (m_ * 255 + 0.5).astype(np.uint8)
    M.flush(); A.flush()
    return sorted(ctx.unknown)


def _rows_star(a):
    return _rows(*a)


def run_overlay(file, base, skip=(), out="overlay", tiles=1, strip=64, scale=1, jobs=1, rows=None,
                finalize=True, log=print):
    """Composite the kit file twice (base black / white) and write out_M_<t>.png, out_A_<t>.png per tile.

    base / skip: layer indices or group paths. jobs > 1 splits the rows over processes (each re-opens
    the file; peak RAM ~1 GB per job for a 24k-wide canvas). Returns the tile PNG paths.
    """
    import os, multiprocessing as mp
    P = parse(file)
    H, W = P["H"] // scale, P["W"] // scale
    if not (os.path.exists(out + "_M.npy") and rows):
        np.lib.format.open_memmap(out + "_M.npy", "w+", np.uint8, (H, W, 3)).flush()
        np.lib.format.open_memmap(out + "_A.npy", "w+", np.uint8, (H, W, 3)).flush()
    ra, rb = rows or (0, H)
    step = -(-(rb - ra) // max(1, jobs * 4) // strip) * strip or strip
    chunks = [(file, base, list(skip), out, y, min(rb, y + step), strip, scale) for y in range(ra, rb, step)]
    t0 = time.time(); unknown = set()
    if jobs > 1:
        with mp.get_context("spawn").Pool(jobs) as pool:
            for i, u in enumerate(pool.imap_unordered(_rows_star, chunks), 1):
                unknown |= set(u); log(f"  {os.path.basename(file)}: {i}/{len(chunks)} chunks  {time.time() - t0:.0f}s")
    else:
        for i, c in enumerate(chunks, 1):
            unknown |= set(_rows(*c)); log(f"  {os.path.basename(file)}: {i}/{len(chunks)} chunks  {time.time() - t0:.0f}s")
    if unknown:
        log(f"  note: blend modes treated as normal: {sorted(unknown)}")
    if not finalize:
        return []
    tw, outs = W // tiles, []
    for t in range(tiles):
        for k in "MA":
            p = f"{out}_{k}_{t + 1}.png"
            Image.fromarray(read_cols(f"{out}_{k}.npy", t * tw, (t + 1) * tw)).save(p); outs.append(p)
    return outs


def read_cols(npy, x0, x1):
    """Columns [x0, x1) of an (H, W, 3) uint8 .npy, read with plain file reads. Slicing a memmap that lives on
    a Windows folder mounted into Linux/WSL can die with SIGBUS (gotcha 18); seek+read cannot."""
    with open(npy, "rb") as f:
        ver = np.lib.format.read_magic(f)
        read_header = {(1, 0): np.lib.format.read_array_header_1_0, (2, 0): np.lib.format.read_array_header_2_0}[ver]
        shape, _, _ = read_header(f)
        base = f.tell(); H, W = shape[0], shape[1]
        out = np.empty((H, x1 - x0, 3), np.uint8)
        for y in range(H):
            f.seek(base + (y * W + x0) * 3)
            out[y] = np.frombuffer(f.read((x1 - x0) * 3), np.uint8).reshape(-1, 3)
    return out


def main():
    ap = argparse.ArgumentParser(description="Kit overlay (M, A) for one PSD/PSB. See run_overlay().")
    ap.add_argument("file")
    ap.add_argument("--base", help="base paint layer: index or group path (required unless --list)")
    ap.add_argument("--out", help="output prefix (required unless --list)"); ap.add_argument("--tiles", type=int, default=1)
    ap.add_argument("--strip", type=int, default=64); ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--skip", default="", help="comma-separated layer indices to hide")
    ap.add_argument("--skip-path", action="append", default=[], help="group path of a layer to hide (repeatable)")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--rows", default="", help="a:b scaled row range (resumes into existing memmaps)")
    ap.add_argument("--no-finalize", action="store_true", help="don't write tile PNGs (chunked runs)")
    ap.add_argument("--list", action="store_true", help="print layer paths and exit")
    a = ap.parse_args()
    if a.list:
        P = parse(a.file)
        for i, p in sorted(layer_paths(P["layers"]).items(), reverse=True):
            ly = P["layers"][i]
            print(f"{i:4d} {'HIDDEN ' if ly.hidden else '       '}{p}")
        return
    if not a.base or not a.out:
        ap.error("--base and --out are required (unless --list)")
    skip = [int(x) for x in a.skip.split(",") if x] + a.skip_path
    rows = tuple(int(v) for v in a.rows.split(":")) if a.rows else None
    outs = run_overlay(a.file, a.base, skip, a.out, a.tiles, a.strip, a.scale, a.jobs, rows, not a.no_finalize)
    print("\n".join(outs) if outs else "chunk done")


if __name__ == "__main__":
    main()
