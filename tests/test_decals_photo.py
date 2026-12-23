"""Image decals (livery_spec) and photo calibration (photo_calibrate): no kit needed."""
import os
import sys

import numpy as np
from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
from livery_spec import Spec, bezier  # noqa: E402
from photo_calibrate import apply, fit, fit_bezier, to_kit  # noqa: E402


def _spec(tmp_path, shape, color=None):
    img = np.zeros((20, 40, 4), np.uint8)
    img[:, :20] = (255, 0, 0, 255)            # left half red (toward the nose on port), right half transparent
    Image.fromarray(img).save(tmp_path / "mark.png")
    layer = {"parts": ["TAIL"], "shape": {"image": "mark.png", "center": [20.0, 6.0], "height": 1.0, **shape}}
    if color:
        layer["color"] = color
    data = {"spec_version": 1, "livery": {"id": "t", "name": "t"},
            "aircraft": {"type": "A320", "engine": "CFM", "wing": "SL"},
            "palette": {"white": "#FFFFFF", "blue": "#0000FF"}, "paint": {"base": "white"}, "layers": [layer]}
    return Spec(data, str(tmp_path / "t.toml"))


def _at(spec, x, dy):
    return spec.paint("TAIL", np.array([[x, 20.0 + dy, 6.0]], np.float32))[0]


def test_decal_readable_and_mirror(tmp_path):
    s = _spec(tmp_path, {})
    assert np.allclose(_at(s, 0.3, -0.5), [1, 0, 0])        # port: left of centre (forward) is red
    assert np.allclose(_at(s, 0.3, +0.5), [1, 1, 1])
    assert np.allclose(_at(s, -0.3, +0.5), [1, 0, 0])       # starboard, readable: red is still on the viewer's left = aft
    m = _spec(tmp_path, {"starboard": "mirror"})
    assert np.allclose(_at(m, -0.3, -0.5), [1, 0, 0])       # mirror: red stays forward on both sides


def test_decal_tint_and_outside(tmp_path):
    s = _spec(tmp_path, {}, color="blue")
    assert np.allclose(_at(s, 0.3, -0.5), [0, 0, 1])
    assert np.allclose(_at(s, 0.3, -1.5), [1, 1, 1])        # outside the 2 m x 1 m decal: base colour


def test_fit_bezier_recovers_curve():
    ctrl = np.array([[-10.5, -1.45], [2.0, -0.95], [10.6, 0.60], [17.4, 3.75]])
    pts = bezier(ctrl, 40)
    got, err = fit_bezier(pts)                               # the fit is a different but equivalent-looking curve
    a, b = bezier(ctrl), bezier(got)
    ys = np.linspace(-10, 17, 200)
    assert err < 0.02 and np.abs(np.interp(ys, a[:, 0], a[:, 1]) - np.interp(ys, b[:, 0], b[:, 1])).max() < 0.02


def test_calibration_round_trip():
    kit = np.array([[-13.45, 0.44], [24.23, 1.94], [21.32, 8.88], [5.0, -1.0]])
    for reflect in (False, True):
        s = (-1 if reflect else 1)
        H = np.array([[25.0 * s, 0.8, 700], [0.6, -25.3, 400], [0, 0, 1]])
        px = apply(H, kit)
        H2 = fit(kit[:2], px[:2], reflect) if not reflect else fit(kit[:2], px[:2], True)
        assert np.abs(to_kit(H2, px[:2]) - kit[:2]).max() < 1e-6
        H3 = fit(kit, px, reflect)                                 # least-squares affine reproduces an affine exactly
        assert np.abs(to_kit(H3, px) - kit).max() < 1e-6


def test_decal_angle_rotates_counterclockwise_on_port(tmp_path):
    s = _spec(tmp_path, {"angle": 90})          # the image's left (red) half turns to the bottom
    below = s.paint("TAIL", np.array([[0.3, 20.0, 5.6]], np.float32))[0]
    above = s.paint("TAIL", np.array([[0.3, 20.0, 6.4]], np.float32))[0]
    assert np.allclose(below, [1, 0, 0]) and np.allclose(above, [1, 1, 1])


def test_titles_start_at_first_window_on_both_sides(tmp_path):
    data = {"spec_version": 1, "livery": {"id": "t", "name": "t"},
            "aircraft": {"type": "A321", "engine": "IAE", "wing": "SL", "designed_for": "A320"},
            "palette": {"white": "#FFFFFF", "blue": "#0000FF"}, "paint": {"base": "white"},
            "layers": [{"parts": ["FUSE"], "color": "blue", "shape": {"text": "HHH", "font": "DejaVuSans-Bold.ttf",
                        "center": ["first_window", 2.3], "height": 0.7, "align": "forward"}}]}
    s = Spec(data, str(tmp_path / "t.toml"))
    y = np.linspace(-14, -4, 5001, dtype=np.float32)
    for x in (2.0, -2.0):                                   # port and starboard
        pos = np.stack([np.full_like(y, x), y, np.full_like(y, 2.3)], -1)
        ink = y[s.paint("FUSE_1", pos)[:, 0] < 0.5]
        assert abs(ink.min() - (-11.71)) < 0.03             # A321 first window, not a retargeted A320 station
