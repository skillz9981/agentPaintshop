"""Concept C: white aircraft, navy swoosh widening aft into a navy fin, ice-silver accent stripe.

All geometry is defined in aircraft metres (Fenix kit FBX space):
  y = longitudinal (nose -11.85 -> tail +22.1), z = vertical (belly ~-1.0, crown ~3.14), x = lateral.
paint(part, pos) -> float32 RGB in [0,1] for every texel given its 3D position.
"""
import numpy as np
from scipy.spatial import cKDTree
from PIL import Image, ImageDraw, ImageFont

# ---- palette (sRGB) -------------------------------------------------------
NAVY = np.array([14, 31, 61]) / 255.0
WHITE = np.array([246, 247, 249]) / 255.0
ICE = np.array([159, 180, 199]) / 255.0

REGISTRATION = "N421JW"

# ---- swoosh edge curve (side projection, y/z metres) -----------------------
FUSE_CURVE = [(-10.5, -1.45), (2.0, -0.95), (10.6, 0.60), (17.4, 3.75)]
CROWN_Z = 3.14
STRIPE_GAP = 0.09      # white gap between navy and ice stripe (m)
STRIPE_W = 0.11        # ice stripe width (m)
FIN_STRIPE_W = 0.20    # ice stripe width on fin (m)
FIN_Z = 3.30           # texels above this (and aft of FIN_Y0) belong to the fin
FIN_Y0 = 13.5
FILLET_Z = 2.90       # TAIL-mesh texels above this (aft of FIN_Y0) are the dorsal fillet

# registration placement (aft fuselage, forward of the horizontal stabiliser)
REG_Y_CENTER = 15.55
REG_Z_CENTER = 1.95
REG_HEIGHT = 0.36      # cap height in metres
REG_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _bezier(pts, n=4000):
    p = np.array(pts, float)
    t = np.linspace(0, 1, n)[:, None]
    if len(p) == 4:
        return ((1 - t) ** 3) * p[0] + 3 * ((1 - t) ** 2) * t * p[1] + 3 * (1 - t) * t ** 2 * p[2] + t ** 3 * p[3]
    return ((1 - t) ** 2) * p[0] + 2 * (1 - t) * t * p[1] + t ** 2 * p[2]


_fuse = _bezier(FUSE_CURVE)
_edge_y, _edge_z = _fuse[:, 0], _fuse[:, 1]


def edge_z(y):
    """Navy/white boundary height for station y (extrapolated flat ahead of the curve, steep aft)."""
    z = np.interp(y, _edge_y, _edge_z, left=-5.0, right=50.0)
    return z


def _offset_curve(curve, dist):
    d = np.gradient(curve, axis=0)
    nrm = np.stack([-d[:, 1], d[:, 0]], 1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm[nrm[:, 1] < 0] *= -1          # normal pointing up
    return curve + nrm * dist


# fuselage stripe centreline sits above the navy edge
_stripe_curve = _offset_curve(_fuse, STRIPE_GAP + STRIPE_W / 2)
_stripe_tree = cKDTree(_stripe_curve)

# fin stripe: starts where the fuselage stripe crosses the crown, sweeps up to the fin tip
_ys = _stripe_curve[np.argmin(np.abs(_stripe_curve[:, 1] - CROWN_Z)), 0]
_fin_curve = _bezier([(_ys, CROWN_Z), (_ys + 2.4, 4.6), (20.55, 9.25)])
_fin_tree = cKDTree(_fin_curve)


_REG_CACHE = {}


def _reg_glyphs():
    if "a" not in _REG_CACHE:
        font = ImageFont.truetype(REG_FONT, 400)
        bbox = font.getbbox(REGISTRATION)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        img = Image.new("L", (tw + 40, th + 40), 0)
        ImageDraw.Draw(img).text((20 - bbox[0], 20 - bbox[1]), REGISTRATION, font=font, fill=255)
        _REG_CACHE["a"] = (np.asarray(img, np.float32) / 255.0, th)
    return _REG_CACHE["a"]


def _reg_mask(y, z, mirror):
    """Rasterise the registration into side-projection space; returns alpha for each (y,z)."""
    a, th = _reg_glyphs()
    scale = REG_HEIGHT / th                     # metres per pixel
    width_m = a.shape[1] * scale
    height_m = a.shape[0] * scale
    u = (y - (REG_Y_CENTER - width_m / 2)) / scale   # reading direction = aft on port side
    if mirror:                                       # starboard: reading direction = forward
        u = ((REG_Y_CENTER + width_m / 2) - y) / scale
    v = ((REG_Z_CENTER + height_m / 2) - z) / scale
    inside = (u >= 0) & (u < a.shape[1] - 1) & (v >= 0) & (v < a.shape[0] - 1)
    out = np.zeros(y.shape, np.float32)
    ui, vi = u[inside].astype(int), v[inside].astype(int)
    out[inside] = a[vi, ui]
    return out


def _aa(d, width_px):
    """Soft step for anti-aliasing: d in metres, positive = inside."""
    return np.clip(d / width_px + 0.5, 0.0, 1.0)


def paint(part, pos, texel_m=0.004):
    x, y, z = pos[..., 0], pos[..., 1], pos[..., 2]
    col = np.broadcast_to(WHITE, pos.shape).astype(np.float32).copy()

    def put(alpha, c):
        alpha = alpha[..., None]
        col[:] = col * (1 - alpha) + c * alpha

    if part in ("FUSE_1", "FUSE_2", "FUSE_3", "TAIL"):
        # navy below the swoosh edge
        put(_aa(edge_z(y) - z, texel_m), NAVY)
        fin = (z > FIN_Z) & (y > FIN_Y0)
        if part == "TAIL":
            put(fin.astype(np.float32), NAVY)
            # dorsal fillet / fin root in navy so no white wedge runs up onto the fin
            put(((z > FILLET_Z) & (y > FIN_Y0)).astype(np.float32), NAVY)
        # ice stripe on the white side of the fuselage edge
        d = np.full(y.shape, np.inf, np.float32)
        near = np.abs(z - edge_z(y)) < 0.6
        if part == "TAIL":
            near &= ~(z > FILLET_Z - 0.35)   # no fuselage stripe on the dorsal fillet / fin root
        if near.any():
            d[near] = _stripe_tree.query(np.stack([y[near], z[near]], 1), distance_upper_bound=1.0, workers=-1)[0]
        put(_aa(STRIPE_W / 2 - d, texel_m), ICE)
        if part == "TAIL" and fin.any():
            d2 = np.full(y.shape, np.inf, np.float32)
            d2[fin] = _fin_tree.query(np.stack([y[fin], z[fin]], 1), distance_upper_bound=1.0, workers=-1)[0]
            put(_aa(FIN_STRIPE_W / 2 - d2, texel_m) * fin, ICE)
        if part in ("FUSE_2", "FUSE_3"):
            side = np.abs(x) > 0.8           # only on the fuselage sides
            reg = np.where(x > 0, _reg_mask(y, z, mirror=False), _reg_mask(y, z, mirror=True)) * side
            put(reg, WHITE)
    elif part == "IAE":
        put(np.ones(y.shape, np.float32), NAVY)
        lip = _aa(0.10 - np.abs(y - (-1.97 + 0.18)), texel_m)
        put(lip, ICE)
    elif part == "Sharklets":
        put(np.ones(y.shape, np.float32), NAVY)
        put(_aa(z - 3.62, texel_m), ICE)       # ice-silver sharklet tips
    elif part == "STABS":
        put(np.ones(y.shape, np.float32), NAVY)
    return col
