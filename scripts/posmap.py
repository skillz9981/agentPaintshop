"""Rasterize mesh triangles into UV space -> per-texel 3D position + normal + coverage.

posmap(npz, R) returns pos (R,R,3) float32, nrm (R,R,3), cov (R,R) bool.
Texels outside the mesh are filled from the nearest covered texel (dilation) so painted
textures bleed past UV seams instead of showing gaps.
"""
import numpy as np
from numba import njit
from scipy import ndimage


@njit(cache=True)
def _raster(uv, pos, nrm, R, out_p, out_n, cov):
    T = uv.shape[0]
    for t in range(T):
        x0 = uv[t, 0, 0] * R; y0 = (1.0 - uv[t, 0, 1]) * R
        x1 = uv[t, 1, 0] * R; y1 = (1.0 - uv[t, 1, 1]) * R
        x2 = uv[t, 2, 0] * R; y2 = (1.0 - uv[t, 2, 1]) * R
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        minx = max(int(np.floor(min(x0, min(x1, x2)))), 0)
        maxx = min(int(np.ceil(max(x0, max(x1, x2)))), R - 1)
        miny = max(int(np.floor(min(y0, min(y1, y2)))), 0)
        maxy = min(int(np.ceil(max(y0, max(y1, y2)))), R - 1)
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
                        out_n[py, px, k] = a * nrm[t, 0, k] + b * nrm[t, 1, k] + c * nrm[t, 2, k]
                    cov[py, px] = True


def posmap(npz_path, R, dilate=True):
    d = np.load(npz_path)
    uv = d["uv"].astype(np.float64); pos = d["pos"].astype(np.float64); nrm = d["nrm"].astype(np.float64)
    out_p = np.zeros((R, R, 3), np.float32); out_n = np.zeros((R, R, 3), np.float32)
    cov = np.zeros((R, R), np.bool_)
    _raster(uv, pos, nrm, R, out_p, out_n, cov)
    if dilate:
        idx = ndimage.distance_transform_edt(~cov, return_distances=False, return_indices=True)
        out_p = out_p[idx[0], idx[1]]
        out_n = out_n[idx[0], idx[1]]
    return out_p, out_n, cov
