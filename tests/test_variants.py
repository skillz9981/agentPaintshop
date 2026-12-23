"""Variant table, retargeting and livery.cfg generation (no kit needed).

    python -m pytest tests/test_variants.py
"""
import os, sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "scripts"))

from variants import CABINS, ENGINES, LANDMARKS, TYPES, WINGS, retarget_y, variant  # noqa: E402
from livery_spec import Spec, SpecError, load_spec  # noqa: E402


def test_every_variant_has_unique_complete_textures():
    for t in TYPES:
        for e in ENGINES:
            for w in WINGS:
                v = variant(t, e, w)
                names = [x.name for x in v.textures]
                assert len(names) == len(set(names))
                fuse = [n for n in names if "_FUSE_" in n]
                assert len(fuse) == (4 if t == "A321" else 3) and all(n.startswith(t) for n in fuse)
                assert f"A320_{e}_COWLING_ALBD" in names
                assert ("A320_SHARKLETS_ALBD" in names) == (w == "SL")
                assert ("A320_WINGTIP_FENCE_ALBD" in names) == (w == "WF")
                assert {"A320_TAIL_ALBD", "A320_STABS_ALBEDO"} <= set(names)


def test_tags_and_cabins():
    assert variant("A319", "IAE", "SL", "Cabin_A319_SD").tags == "A319,IAE,SL,Cabin_A319_SD"
    assert variant("A320", "CFM", "WF").tags == "A320,CFM,WF"
    with pytest.raises(ValueError):
        variant("A320", "IAE", "SL", "Cabin_A319_SD")
    assert CABINS["A320"] == ()


def test_retarget_landmarks_map_exactly():
    for src in TYPES:
        for dst in TYPES:
            a, b = LANDMARKS[src], LANDMARKS[dst]
            ys = np.array([a.nose, a.cyl_start, a.wing_le_root, a.wing_te_root, a.cyl_end, a.tail])
            want = np.array([b.nose, b.cyl_start, b.wing_le_root, b.wing_te_root, b.cyl_end, b.tail])
            assert np.allclose(retarget_y(ys, src, dst), want)
            # round trip
            y = np.linspace(a.nose - 1, a.tail + 1, 200)
            assert np.allclose(retarget_y(retarget_y(y, src, dst), dst, src), y)


def test_fin_lands_on_fin():
    # the fin is the same structure on every type: its root LE must map to within 2 cm
    for dst in ("A320", "A321"):
        got = float(retarget_y(np.float64(LANDMARKS["A319"].fin_le_root), "A319", dst))
        assert abs(got - LANDMARKS[dst].fin_le_root) < 0.02


def _spec(**aircraft):
    base = {"spec_version": 1, "livery": {"id": "t", "name": "T", "registration": "N1"},
            "aircraft": {"type": "A320", "engine": "IAE", "wing": "WF", **aircraft},
            "palette": {"w": "#FFFFFF", "n": "#000080"}, "paint": {"base": "w", "flat": {"FENCE": "n"}},
            "layers": [{"parts": ["FUSE_1"], "color": "n", "shape": "all"}]}
    return Spec(base)


def test_spec_validation():
    s = _spec()
    assert s.variant.tags == "A320,IAE,WF"
    assert np.allclose(s.flat_color("FENCE"), [0, 0, 128 / 255])
    assert np.allclose(s.flat_color("STABS"), [1, 1, 1])          # defaults to base
    with pytest.raises(SpecError):
        _spec(cabin="Cabin_A319_SD")
    with pytest.raises(SpecError):
        _spec(designed_for="A350")


def test_livery_cfg_matches_installed_n421jw():
    from make_package import livery_cfg
    cfg = livery_cfg(load_spec(os.path.join(REPO, "specs", "n421jw.toml")))
    assert 'required_tags = "A319,IAE,SL,Cabin_A319_SD"' in cfg
    assert 'atc_id = "N421JW"' in cfg and 'fnx_selcal_code = "DK-HM"' in cfg and "fnx_wingbox_type = 1" in cfg


def test_retargeted_text_is_not_stretched():
    s = load_spec(os.path.join(REPO, "specs", "test_a320_iae_sl.toml"))
    ref = load_spec(os.path.join(REPO, "specs", "n421jw.toml"))
    lyr = next(l for l in s.layers if "text" in l.shape)
    lyr_ref = next(l for l in ref.layers if "text" in l.shape)

    def width(spec, layer, yc):
        y = np.linspace(yc - 3, yc + 3, 6001).astype(np.float32)
        z = np.full_like(y, layer.shape["center"][1])
        x = np.full_like(y, 1.9)
        a = spec._alpha(layer.shape, x, y, z, 0.004, y_true=y)
        on = np.where(a > 0.5)[0]
        return y[on[-1]] - y[on[0]], (y[on[-1]] + y[on[0]]) / 2

    w_ref, c_ref = width(ref, lyr_ref, 15.55)
    yc = float(retarget_y(np.float64(15.55), "A319", "A320"))
    w, c = width(s, lyr, yc)
    assert abs(w - w_ref) < 0.02 and abs(c - yc) < 0.05


def test_a321_spec_covers_all_four_fuselage_tiles():
    s = load_spec(os.path.join(REPO, "specs", "test_a321_iae_sl.toml"))
    assert {"FUSE_1", "FUSE_2", "FUSE_3", "FUSE_4"} <= set(s.parts)
    n = load_spec(os.path.join(REPO, "specs", "n421jw.toml"))
    assert "FUSE_4" not in n.parts                                   # unretargeted specs keep their tile lists


def test_a321_fuse4_hides_flaps_under_the_mesh_only():
    tex = {t.name: t for t in variant("A321", "IAE", "SL", "Cabin_A321_TwoClass").textures}
    assert tex["A321_FUSE_4_ALBD"].mesh_hide == ("Flaps",)
    assert all(not t.mesh_hide for n, t in tex.items() if n != "A321_FUSE_4_ALBD")


def test_wing_mounted_parts_are_not_retargeted():
    # engines/sharklets sit at the same coordinates on every type: a retargeted spec must paint them like the original
    s = load_spec(os.path.join(REPO, "specs", "test_a321_iae_sl.toml"))
    ref = load_spec(os.path.join(REPO, "specs", "n421jw.toml"))
    y = np.linspace(-2.0, 2.2, 400, dtype=np.float32)
    pos = np.stack([np.full_like(y, 5.0), y, np.full_like(y, -1.0)], -1)
    assert np.allclose(s.paint("IAE", pos), ref.paint("IAE", pos))
