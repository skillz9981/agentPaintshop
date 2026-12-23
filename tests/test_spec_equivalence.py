"""The N421JW spec must paint exactly what the original hand-coded design did.

tests/legacy_design_n421jw.py is the design module the installed N421JW package was built from (kept
unchanged as the oracle). This test needs no paint kit: it samples dense synthetic point grids that cover
every part, the registration and the stripe/fin transitions. If work/mesh/*.npz exist (from
mesh_export.py) it also checks every mesh vertex.

    python tests/test_spec_equivalence.py        (or: pytest tests)
"""
import glob, os, sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(REPO, "scripts"), HERE]

import legacy_design_n421jw as legacy  # noqa: E402
from livery_spec import load_spec  # noqa: E402

legacy.REG_FONT = os.path.join(REPO, "fonts", "DejaVuSans-Bold.ttf")
SPEC = load_spec(os.path.join(REPO, "specs", "n421jw.toml"))
TOL = 1e-5           # float32 noise; one 8-bit level is 3.9e-3

# (part, y range, z range) for the grids; x is sampled on both sides
BOXES = {
    "FUSE_1": ((-12, 0), (-2.2, 3.4)), "FUSE_2": ((-1, 11), (-2.2, 3.4)), "FUSE_3": ((10, 22.5), (-2.2, 3.4)),
    "TAIL": ((12, 22.5), (-1, 9.5)), "IAE": ((-5, 1), (-2.5, 0.5)), "Sharklets": ((5, 10), (1.5, 5)),
}


def grid(yr, zr, n=600):
    y, z = np.meshgrid(np.linspace(*yr, n), np.linspace(*zr, n))
    out = []
    for x in (1.9, -1.9, 0.5):
        out.append(np.stack([np.full_like(y, x), y, z], -1))
    return np.stack(out).astype(np.float32)


def check(part, pos, texel_m=0.004):
    a = legacy.paint(part, pos, texel_m=texel_m)
    b = SPEC.paint(part, pos, texel_m=texel_m)
    d = np.abs(a - b).max()
    assert d <= TOL, f"{part}: max diff {d:.2e} at {np.unravel_index(np.abs(a - b).argmax(), a.shape)}"
    return d


def test_palette():
    for k, v in (("navy", legacy.NAVY), ("white", legacy.WHITE), ("ice", legacy.ICE)):
        assert np.allclose(SPEC.palette[k], v)
    assert np.allclose(SPEC.base, legacy.WHITE) and np.allclose(SPEC.flat["STABS"], legacy.NAVY)


def test_grids():
    for part, (yr, zr) in BOXES.items():
        for texel_m in (0.004, 0.008):
            check(part, grid(yr, zr), texel_m)


def test_registration_dense():
    pos = grid((13.5, 17.6), (1.6, 2.3), n=1200)
    d = check("FUSE_3", pos)
    painted = (legacy.paint("FUSE_3", pos) != legacy.paint("FUSE_3", pos * [0, 1, 1])).any()  # x=0 -> no reg
    assert painted, "registration grid does not hit the text"
    return d


def test_mesh_vertices():
    files = glob.glob(os.path.join(REPO, "work", "mesh", "*.npz"))
    for f in files:
        part = os.path.basename(f)[:-4]
        if part in BOXES:
            check(part, np.load(f)["pos"].reshape(-1, 1, 3).astype(np.float32))
    return len(files)


if __name__ == "__main__":
    test_palette(); test_grids(); test_registration_dense(); n = test_mesh_vertices()
    print(f"OK: spec matches legacy design (grids, registration{', %d mesh files' % n if n else ''})")
