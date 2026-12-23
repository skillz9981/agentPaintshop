"""Load a livery design spec (TOML) and paint it on per-texel 3D positions.

    spec = load_spec("specs/n421jw.toml")
    rgb = spec.paint("FUSE_2", pos, texel_m=0.004)   # pos (..., 3) aircraft metres -> float32 RGB 0..1

The format is documented in references/design-spec.md. Loading checks the whole spec and raises
SpecError naming the offending key, so a spec written by hand or by Claude fails early and clearly.
"""
from __future__ import annotations

import ntpath
import os
import re
import tomllib
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIRS = [os.path.join(REPO, "fonts"), os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"),
             "/usr/share/fonts/truetype/dejavu"]
KNOWN_PARTS = {"FUSE", "FUSE_1", "FUSE_2", "FUSE_3", "FUSE_4", "TAIL", "IAE", "CFM", "Sharklets", "STABS", "FENCE"}
CURVE_SAMPLES = 4000
TEXT_RENDER_PX = 400        # glyphs are rasterised at this font size, then scaled to `height`


class SpecError(ValueError):
    pass


# Specs get shared, so treat them as untrusted: folder names, livery.cfg values and asset paths are checked here,
# before anything touches the disk.
_FOLDER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ._-]{0,62}[A-Za-z0-9_-])?")
_DEVICE = re.compile(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", re.I)


def folder_name(s, where):
    """s, if it is safe to use as a single folder name on Windows; else SpecError."""
    if not isinstance(s, str) or not _FOLDER.fullmatch(s) or _DEVICE.fullmatch(s):
        raise SpecError(f"{where}: {s!r} must be a plain folder name (up to 64 letters, digits, spaces and . _ -; "
                        "starting with a letter or digit, not ending in a space or dot)")
    return s


def _cfg_text(s, where):
    """Text written between quotes in livery.cfg: no quotes or line breaks, which could add other settings."""
    if not isinstance(s, str) or '"' in s or not s.isprintable():
        raise SpecError(f"{where}: {s!r} must be one line of text without double quotes")
    return s


def _inside(root, name):
    """root/name, or None if name is absolute, on a drive or network share, or climbs out of root. Purely
    textual: merely looking up a \\\\server\\share path makes Windows send the user's credentials there."""
    if not isinstance(name, str) or not name or ":" in name or "\0" in name or name[0] in "/\\":
        return None
    rel = ntpath.normpath(name)
    if rel.split("\\")[0] in ("..", "."):
        return None
    return os.path.join(root, *rel.split("\\"))


def _hex(s, where):
    s = str(s).lstrip("#")
    if len(s) != 6:
        raise SpecError(f"{where}: colour must be #RRGGBB, got {s!r}")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)]) / 255.0


def _keys(d, allowed, where, required=()):
    if not isinstance(d, dict):
        raise SpecError(f"{where}: expected a table, got {type(d).__name__}")
    extra = set(d) - set(allowed)
    if extra:
        raise SpecError(f"{where}: unknown key(s) {sorted(extra)}; allowed {sorted(allowed)}")
    missing = [k for k in required if k not in d]
    if missing:
        raise SpecError(f"{where}: missing key(s) {missing}")


def bezier(pts, n=CURVE_SAMPLES):
    p = np.array(pts, float)
    t = np.linspace(0, 1, n)[:, None]
    if len(p) == 4:
        return ((1 - t) ** 3) * p[0] + 3 * ((1 - t) ** 2) * t * p[1] + 3 * (1 - t) * t ** 2 * p[2] + t ** 3 * p[3]
    if len(p) == 3:
        return ((1 - t) ** 2) * p[0] + 2 * (1 - t) * t * p[1] + t ** 2 * p[2]
    raise SpecError(f"bezier needs 3 or 4 points, got {len(p)}")


def offset_curve(curve, dist):
    d = np.gradient(curve, axis=0)
    nrm = np.stack([-d[:, 1], d[:, 0]], 1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm[nrm[:, 1] < 0] *= -1          # normal pointing up
    return curve + nrm * dist


def aa(d, width):
    """Soft step for anti-aliasing: d in metres, positive = inside."""
    return np.clip(d / width + 0.5, 0.0, 1.0)


@dataclass
class Curve:
    pts: np.ndarray                    # (n, 2) samples, [y, z]
    below: float = -5.0
    above: float = 50.0
    _tree: cKDTree | None = None

    def z_at(self, y):
        return np.interp(y, self.pts[:, 0], self.pts[:, 1], left=self.below, right=self.above)

    def dist(self, y, z, mask):
        if self._tree is None:
            self._tree = cKDTree(self.pts)
        d = np.full(y.shape, np.inf, np.float32)
        if mask.any():
            d[mask] = self._tree.query(np.stack([y[mask], z[mask]], 1), distance_upper_bound=1.0, workers=-1)[0]
        return d


@dataclass
class Layer:
    name: str
    parts: list
    color: np.ndarray
    shape: object
    where: dict = field(default_factory=dict)
    unless: dict = field(default_factory=dict)


CLIP_KEYS = {"y_gt", "y_lt", "z_gt", "z_lt", "x_gt", "x_lt", "abs_x_gt", "abs_x_lt"}


def _clip(c, x, y, z):
    m = np.ones(y.shape, bool)
    for k, v in c.items():
        axis, op = k.rsplit("_", 1)
        a = {"x": x, "y": y, "z": z, "abs_x": np.abs(x)}[axis]
        m &= (a > v) if op == "gt" else (a < v)
    return m


class Spec:
    def __init__(self, data: dict, path: str = "<spec>"):
        self.path = path
        self.dir = os.path.dirname(os.path.abspath(path)) if path != "<spec>" else os.getcwd()
        _keys(data, {"spec_version", "livery", "aircraft", "palette", "paint", "curves", "layers", "kit", "fnx",
                     "atc"}, "spec", required=("spec_version", "livery", "aircraft", "palette", "paint", "layers"))
        if data["spec_version"] != 1:
            raise SpecError(f"spec_version {data['spec_version']} not supported (expected 1)")
        _keys(data["livery"], {"id", "creator", "name", "registration"}, "livery", required=("id", "name"))
        _keys(data["aircraft"], {"type", "engine", "wing", "cabin", "designed_for"}, "aircraft",
              required=("type", "engine", "wing"))
        self.livery, self.aircraft = data["livery"], dict(data["aircraft"])
        for key in ("id", "creator"):
            if key in self.livery:
                folder_name(self.livery[key], f"livery.{key}")
        for key in ("name", "registration"):
            if key in self.livery:
                _cfg_text(self.livery[key], f"livery.{key}")
        from variants import variant, TYPES
        try:
            self.variant = variant(self.aircraft["type"], self.aircraft["engine"], self.aircraft["wing"],
                                   self.aircraft.get("cabin"))
        except ValueError as e:
            raise SpecError(f"aircraft: {e}") from None
        self.designed_for = self.aircraft.get("designed_for", self.aircraft["type"])
        if self.designed_for not in TYPES:
            raise SpecError(f"aircraft.designed_for: {self.designed_for!r} not one of {TYPES}")
        k = data.get("kit", {})
        _keys(k, {"hide_bare_metal", "hide", "show"}, "kit")
        self.kit = {"hide_bare_metal": bool(k.get("hide_bare_metal", False)),
                    "hide": list(k.get("hide", [])), "show": list(k.get("show", []))}
        self.fnx = dict(data.get("fnx", {}))
        for key, val in self.fnx.items():
            if not re.fullmatch(r"fnx_[A-Za-z0-9_]+", key):
                raise SpecError(f"fnx.{key}: Fenix options start with fnx_ (see references/fenix-2024-format.md)")
            if not isinstance(val, (bool, int, float)):
                _cfg_text(val, f"fnx.{key}")
        self.atc = dict(data.get("atc", {}))
        _keys(self.atc, {"atc_airline", "icao_airline", "atc_parking_types", "atc_parking_codes", "atc_flight_number"},
              "atc")
        for key, val in self.atc.items():
            if not isinstance(val, (bool, int, float)):
                _cfg_text(val, f"atc.{key}")
        self.palette = {k: _hex(v, f"palette.{k}") for k, v in data["palette"].items()}

        p = data["paint"]
        _keys(p, {"base", "flat"}, "paint", required=("base",))
        self.base = self.color(p["base"], "paint.base")
        self.flat = {part: self.color(c, f"paint.flat.{part}") for part, c in p.get("flat", {}).items()}
        for part in self.flat:
            self._part(part, "paint.flat")

        self.curves: dict[str, Curve] = {}
        for name, c in data.get("curves", {}).items():
            self.curves[name] = self._curve(name, c)

        self._glyphs = {}
        self._images = {}
        self.layers = [self._layer(i, l) for i, l in enumerate(data["layers"])]

    # ---- parsing ---------------------------------------------------------------------------------
    def color(self, c, where):
        if isinstance(c, str) and c in self.palette:
            return self.palette[c]
        if isinstance(c, str) and c.startswith("#"):
            return _hex(c, where)
        raise SpecError(f"{where}: {c!r} is neither a palette name ({sorted(self.palette)}) nor #RRGGBB")

    def _part(self, part, where):
        if part not in KNOWN_PARTS:
            raise SpecError(f"{where}: unknown part {part!r}; known {sorted(KNOWN_PARTS)}")

    def _curve(self, name, c):
        where = f"curves.{name}"
        _keys(c, {"bezier", "offset", "below", "above"}, where)
        if ("bezier" in c) == ("offset" in c):
            raise SpecError(f"{where}: give exactly one of bezier / offset")
        if "offset" in c:
            o = c["offset"]
            _keys(o, {"curve", "distance"}, f"{where}.offset", required=("curve", "distance"))
            base = self._ref_curve(o["curve"], f"{where}.offset")
            pts = offset_curve(base.pts, o["distance"])
        else:
            raw, first = [], None
            for i, q in enumerate(c["bezier"]):
                w = f"{where}.bezier[{i}]"
                if isinstance(q, dict) and "on" in q:      # point on another curve, at a given height
                    _keys(q, {"on", "z"}, w, required=("on", "z"))
                    src = self._ref_curve(q["on"], w).pts
                    q = [src[np.argmin(np.abs(src[:, 1] - q["z"])), 0], q["z"]]
                elif isinstance(q, dict):                  # relative to the first point
                    _keys(q, {"dy", "z"}, w, required=("dy", "z"))
                    if first is None:
                        raise SpecError(f"{w}: a dy point cannot come first")
                    q = [first[0] + q["dy"], q["z"]]
                if len(q) != 2:
                    raise SpecError(f"{w}: expected [y, z]")
                raw.append(q)
                first = first if first is not None else q
            pts = bezier(raw)
        return Curve(pts, c.get("below", -5.0), c.get("above", 50.0))

    def _ref_curve(self, name, where):
        if name not in self.curves:
            raise SpecError(f"{where}: curve {name!r} is not defined (define curves before using them)")
        return self.curves[name]

    def _layer(self, i, l):
        where = f"layers[{i}]"
        _keys(l, {"name", "parts", "color", "shape", "where", "unless"}, where, required=("parts", "shape"))
        where = f"layers[{i}] ({l.get('name', '')})"
        is_image = isinstance(l["shape"], dict) and "image" in l["shape"]
        if "color" not in l and not is_image:
            raise SpecError(f"{where}: missing key(s) ['color'] (only image layers may leave it out)")
        for part in l["parts"]:
            self._part(part, where)
        for k in ("where", "unless"):
            _keys(l.get(k, {}), CLIP_KEYS, f"{where}.{k}")
        s = l["shape"]
        if s != "all":
            if not isinstance(s, dict):
                raise SpecError(f"{where}.shape: expected \"all\" or a table")
            kind = [k for k in ("below", "stripe", "text", "image", "band", "above") if k in s]
            if len(kind) != 1:
                raise SpecError(f"{where}.shape: needs exactly one of below / stripe / text / image / band / above")
            allowed = {"below": {"below"}, "stripe": {"stripe", "width", "near", "near_dz"},
                       "text": {"text", "font", "center", "height", "align"}, "band": {"band", "center", "half_width"},
                       "image": {"image", "center", "height", "width", "angle", "starboard", "wrap"},
                       "above": {"above", "value"}}[kind[0]]
            optional = {"near", "near_dz", "height", "width", "angle", "starboard", "wrap", "align"}
            _keys(s, allowed, f"{where}.shape", required=tuple(allowed - optional))
            if "image" in s:
                if ("height" in s) == ("width" in s):
                    raise SpecError(f"{where}.shape: give exactly one of height / width for an image")
                if s.get("starboard", "readable") not in ("readable", "mirror"):
                    raise SpecError(f"{where}.shape.starboard: \"readable\" or \"mirror\"")
                self._image(s["image"], f"{where}.shape")
            for k in ("below", "stripe", "near"):
                if k in s:
                    self._ref_curve(s[k], f"{where}.shape")
            if "text" in s:
                self._font(s["font"], f"{where}.shape")
                if s.get("align", "center") not in ("center", "forward", "aft"):
                    raise SpecError(f"{where}.shape.align: \"center\", \"forward\" or \"aft\"")
            if isinstance(s.get("center"), list) and isinstance(s["center"][0], str):
                from variants import WINDOWS
                if "text" not in s:
                    raise SpecError(f"{where}.shape.center: named stations ({sorted(WINDOWS['A320'])}) are for text")
                if s["center"][0] not in WINDOWS[self.aircraft["type"]]:
                    raise SpecError(f"{where}.shape.center: {s['center'][0]!r} is not one of {sorted(WINDOWS['A320'])}")
            for k in ("band", "above"):
                if k in s and s[k] not in ("x", "y", "z"):
                    raise SpecError(f"{where}.shape.{k}: axis must be x, y or z")
        color = self.color(l["color"], f"{where}.color") if "color" in l else None
        return Layer(l.get("name", where), self._fuse_parts(l["parts"]), color, s,
                     l.get("where", {}), l.get("unless", {}))

    def _fuse_parts(self, parts):
        """"FUSE" means every fuselage tile of the target type. Fuselage tiles also don't line up between types
        (the A321 has four, and its tile split differs), so a design retargeted from another type paints every
        fuselage tile it touched on its own type; painting is in metres, so extra tiles cost time, not accuracy."""
        from variants import FUSE_KIT
        tiles = [f"FUSE_{i}" for i in range(1, FUSE_KIT[self.aircraft["type"]][1] + 1)]
        out = [p for p in parts if not p.startswith("FUSE")]
        if "FUSE" in parts or (self.designed_for != self.aircraft["type"] and any(p.startswith("FUSE_") for p in parts)):
            return tiles + out
        return [p for p in parts if p.startswith("FUSE_")] + out

    def _asset(self, name, where, what):
        return self._find(name, [self.dir, REPO], where, what)

    @staticmethod
    def _find(name, roots, where, what):
        paths = [_inside(d, name) for d in roots]
        if None in paths:
            raise SpecError(f"{where}: {what} {name!r} must be a relative path that stays inside its folder; "
                            "copy the file next to the spec")
        for p in paths:
            if os.path.isfile(p):
                return p
        raise SpecError(f"{where}: {what} {name!r} not found in {roots}")

    def _image(self, name, where="image"):
        """Decal image as premultiplied float RGBA (H, W, 4); a plain RGB image is treated as opaque."""
        if name not in self._images:
            a = np.asarray(Image.open(self._asset(name, where, "image")).convert("RGBA"), np.float32) / 255.0
            a[..., :3] *= a[..., 3:4]
            self._images[name] = a
        return self._images[name]

    def _decal(self, s, x, y, z, moved):
        """Sample an image decal in the side view. Returns premultiplied RGBA (..., 4).

        Port (+x) sees the image as drawn, nose on the left. Starboard is `readable` by default (looks the same
        as on port, so text and logos read normally; the tilt is mirrored with the geometry) or `mirror` (the
        port mapping seen from the other side, so a directional mark faces the nose on both sides)."""
        img = self._image(s["image"])
        H, W = img.shape[:2]
        yc, zc = s["center"]
        if moved and self.designed_for != self.aircraft["type"]:   # move the decal, don't stretch it
            from variants import retarget_y
            yc = float(retarget_y(np.float64(yc), self.designed_for, self.aircraft["type"]))
        m = s["height"] / H if "height" in s else s["width"] / W     # metres per image pixel
        out = np.zeros(y.shape + (4,), np.float32)
        h, dz = y - yc, z - zc
        near = h * h + dz * dz < (0.5 * m * np.hypot(W, H) + m) ** 2  # only texels the decal can reach
        if not near.any():
            return out
        h, dz = h[near], dz[near]
        th = np.full(h.shape, np.radians(s.get("angle", 0.0)), np.float32)
        if s.get("starboard", "readable") == "readable":
            stb = x[near] <= 0
            h = np.where(stb, -h, h); th = np.where(stb, -th, th)
        u = (np.cos(th) * h + np.sin(th) * dz) / m + W / 2 - 0.5
        v = (np.sin(th) * h - np.cos(th) * dz) / m + H / 2 - 0.5
        out[near] = _bilinear(img, u, v)
        return out

    def _font(self, name, where):
        return self._find(name, [self.dir] + FONT_DIRS, where, "font")

    # ---- painting --------------------------------------------------------------------------------
    def flat_color(self, part):
        """Colour for a part the kit has no mesh for (STABS, FENCE): spec paint.flat, else the base colour."""
        return self.flat.get(part, self.base)

    @property
    def parts(self):
        return sorted({p for l in self.layers for p in l.parts} | set(self.flat))

    def _text_alpha(self, s, y, z, mirror):
        key = (s["text"], s["font"])
        if key not in self._glyphs:
            font = ImageFont.truetype(self._font(s["font"], "text"), TEXT_RENDER_PX)
            bbox = font.getbbox(s["text"])
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            img = Image.new("L", (tw + 40, th + 40), 0)
            ImageDraw.Draw(img).text((20 - bbox[0], 20 - bbox[1]), s["text"], font=font, fill=255)
            self._glyphs[key] = (np.asarray(img, np.float32) / 255.0, th)
        a, th = self._glyphs[key]
        yc, zc = s["center"]
        if isinstance(yc, str):                        # a named station on the target type (variants.WINDOWS)
            from variants import WINDOWS
            yc = WINDOWS[self.aircraft["type"]][yc]
        elif self.designed_for != self.aircraft["type"]:          # move the text, don't stretch it
            from variants import retarget_y
            yc = float(retarget_y(np.float64(yc), self.designed_for, self.aircraft["type"]))
        scale = s["height"] / th                       # metres per glyph pixel
        width_m, height_m = a.shape[1] * scale, a.shape[0] * scale
        align = s.get("align", "center")
        if align != "center":                          # y is where the text's nose-side (aft) end of ink sits
            cols = np.where(a.max(0) > 0.5)[0]
            half_ink = (cols[-1] + 1 - cols[0]) * scale / 2
            ink_mid = (cols[0] + cols[-1] + 1) / 2 * scale - width_m / 2   # ink centre vs image centre, metres
            yc = yc + half_ink if align == "forward" else yc - half_ink
            yc = yc - ink_mid if not mirror else yc + ink_mid
        if mirror:                                     # starboard: text reads tail -> nose
            u = ((yc + width_m / 2) - y) / scale
        else:                                          # port (+x): text reads nose -> tail
            u = (y - (yc - width_m / 2)) / scale
        v = ((zc + height_m / 2) - z) / scale
        inside = (u >= 0) & (u < a.shape[1] - 1) & (v >= 0) & (v < a.shape[0] - 1)
        out = np.zeros(y.shape, np.float32)
        out[inside] = a[v[inside].astype(int), u[inside].astype(int)]
        return out

    def _alpha(self, s, x, y, z, texel_m, y_true=None):
        if s == "all":
            return np.ones(y.shape, np.float32)
        if "below" in s:
            return aa(self.curves[s["below"]].z_at(y) - z, texel_m)
        if "stripe" in s:
            mask = np.ones(y.shape, bool)
            if "near" in s:
                mask = np.abs(z - self.curves[s["near"]].z_at(y)) < s.get("near_dz", 0.6)
            return aa(s["width"] / 2 - self.curves[s["stripe"]].dist(y, z, mask), texel_m)
        if "band" in s:
            a = {"x": x, "y": y, "z": z}[s["band"]]
            return aa(s["half_width"] - np.abs(a - s["center"]), texel_m)
        if "above" in s:
            a = {"x": x, "y": y, "z": z}[s["above"]]
            return aa(a - s["value"], texel_m)
        if "text" in s:
            yt = y if y_true is None else y_true
            return np.where(x > 0, self._text_alpha(s, yt, z, mirror=False), self._text_alpha(s, yt, z, mirror=True))
        raise AssertionError(s)

    def has_decals(self, part):
        return any(part in l.parts and isinstance(l.shape, dict) and "image" in l.shape for l in self.layers)

    def paint(self, part, pos, texel_m=0.004, side=None):
        """pos (..., 3) aircraft metres -> float32 RGB in [0, 1].

        side (...,) optional |normal.x| per texel: image decals fade out where the surface turns away from the
        side view (leading/trailing edges, crown, belly) unless the layer sets wrap = true (gotcha 30)."""
        x, y, z = pos[..., 0], pos[..., 1], pos[..., 2]
        y_true = y
        if self.designed_for != self.aircraft["type"] and (part.startswith("FUSE") or part == "TAIL"):
            # evaluate the fuselage design in its own stations. Wing-mounted parts (engines, sharklets,
            # fences) sit at the same coordinates on every type, so they are never retargeted (gotcha 28).
            from variants import retarget_y
            y = retarget_y(y, self.aircraft["type"], self.designed_for).astype(np.float32)
        col = np.broadcast_to(self.base, pos.shape).astype(np.float32).copy()
        moved = part.startswith("FUSE") or part == "TAIL"
        for l in self.layers:
            if part not in l.parts:
                continue
            if isinstance(l.shape, dict) and "image" in l.shape:
                yt = y_true if moved else y
                rgba = self._decal(l.shape, x, yt, z, moved)
                k = np.ones(y.shape, np.float32)
                if side is not None and not l.shape.get("wrap", False):
                    k = k * np.clip((side - 0.3) / 0.3, 0.0, 1.0)
                if l.where:
                    k = k * _clip(l.where, x, y, z)
                if l.unless:
                    k = k * ~_clip(l.unless, x, y, z)
                a = (rgba[..., 3] * k)[..., None]
                rgb = l.color * a if l.color is not None else rgba[..., :3] * k[..., None]
                col[:] = col * (1 - a) + rgb
                continue
            alpha = self._alpha(l.shape, x, y, z, texel_m, y_true)
            if l.where:
                alpha = alpha * _clip(l.where, x, y, z)
            if l.unless:
                alpha = alpha * ~_clip(l.unless, x, y, z)
            alpha = alpha[..., None]
            col[:] = col * (1 - alpha) + l.color * alpha
        return col


def _bilinear(img, u, v):
    """Sample img (H, W, C) at float pixel coords (u = column, v = row); zero outside."""
    H, W = img.shape[:2]
    u0 = np.floor(u).astype(np.int64); v0 = np.floor(v).astype(np.int64)
    fu = (u - u0).astype(np.float32)[..., None]; fv = (v - v0).astype(np.float32)[..., None]
    out = np.zeros(u.shape + (img.shape[2],), np.float32)
    for dv, wv in ((0, 1 - fv), (1, fv)):
        for du, wu in ((0, 1 - fu), (1, fu)):
            uu, vv = u0 + du, v0 + dv
            ok = (uu >= 0) & (uu < W) & (vv >= 0) & (vv < H)
            out[ok] += (wu * wv)[ok] * img[vv[ok], uu[ok]]
    return out


def load_spec(path) -> Spec:
    with open(path, "rb") as f:
        try:
            data = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise SpecError(f"{path}: {e}") from None
    return Spec(data, path)


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        s = load_spec(p)
        print(f"{p}: OK  {s.livery['name']}  parts={s.parts}  layers={len(s.layers)}")
