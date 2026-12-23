"""Specs are shared between people: a hostile one must not delete, write or read outside its folders."""
import copy
import os
import sys
import tomllib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import livery_spec  # noqa: E402
import make_package  # noqa: E402
from livery_spec import Spec, SpecError  # noqa: E402

PATH = os.path.join(ROOT, "specs", "examples", "lumen_a320.toml")
with open(PATH, "rb") as _f:
    BASE = tomllib.load(_f)

BAD_NAMES = ["x/..", "x\\..", "..", ".", "", "a/b", "C:/x", "C:x", "/x", "\\\\host\\share", "x.", "x ", "x\n", "NUL",
             "con.txt", "a" * 65, 7]
BAD_PATHS = ["\\\\host.invalid\\share\\a", "//host.invalid/share/a", "/\\host.invalid/a", "C:/a", "C:a", "/a", "../a",
             "x/../../a", "x\\..\\..\\a", "\\\\?\\C:\\a", "", ".", 7]


def data(**tables):
    d = copy.deepcopy(BASE)
    for t, kv in tables.items():
        d.setdefault(t, {}).update(kv)
    return d


@pytest.mark.parametrize("key", ["id", "creator"])
@pytest.mark.parametrize("value", BAD_NAMES)
def test_folder_names(key, value):
    with pytest.raises(SpecError, match=f"livery.{key}"):
        Spec(data(livery={key: value}), PATH)


@pytest.mark.parametrize("table,key", [("livery", "name"), ("livery", "registration"), ("fnx", "fnx_selcal_code"),
                                       ("atc", "atc_airline")])
@pytest.mark.parametrize("value", ['a"\nx = "1', "a\nb", "a\rb", 'a"b', "a\u2028b", ["a"]])
def test_cfg_text(table, key, value):
    with pytest.raises(SpecError, match=f"{table}.{key}"):
        Spec(data(**{table: {key: value}}), PATH)


def test_fnx_key_cannot_add_lines():
    with pytest.raises(SpecError):
        Spec(data(fnx={"fnx_a = 1\nx": 1}), PATH)


@pytest.mark.parametrize("kind", ["image", "font"])
@pytest.mark.parametrize("value", BAD_PATHS)
def test_asset_paths_refused_before_lookup(kind, value, monkeypatch):
    d = data()
    shape = {"image": value} if kind == "image" else {"text": "A", "font": value}
    d["layers"] = [{"parts": ["TAIL"], "color": "#ffffff", "shape": {**shape, "center": [0, 0], "height": 1}}]

    def no_lookup(p):
        raise AssertionError(f"looked up {p}")
    monkeypatch.setattr(livery_spec.os.path, "isfile", no_lookup)
    with pytest.raises(SpecError, match="relative path"):
        Spec(d, PATH)


@pytest.fixture
def built(tmp_path):
    spec = Spec(data(), PATH)
    tex, com = tmp_path / "tex", tmp_path / "Packages" / "Community"
    tex.mkdir()
    (com / "other-addon").mkdir(parents=True)
    for t in spec.variant.textures:
        (tex / f"{t.name}.PNG.KTX2").write_bytes(b"x")
    return spec, tex, com, tmp_path


def test_install_and_reinstall_touch_only_this_livery(built):
    spec, tex, com, tmp = built
    for _ in range(2):
        pkg = make_package.build_package(spec, str(tex), None, str(tmp / "out"))
        make_package.install(spec, pkg, str(com))
    assert sorted(p.name for p in com.iterdir()) == ["fnx-livery-lumen-a320", "other-addon"]


@pytest.mark.parametrize("key,value", [("id", "x/.."), ("package", ".."), ("package", "x/.."), ("creator", "../../x")])
def test_packager_refuses_even_if_loading_did_not(built, key, value):
    spec, tex, com, tmp = built
    pkg = make_package.build_package(spec, str(tex), None, str(tmp / "out"))
    spec.livery[key] = value                       # past the loader's checks
    with pytest.raises(SpecError):
        make_package.build_package(spec, str(tex), None, str(tmp / "out"))
    if key != "creator":
        with pytest.raises(SpecError):
            make_package.install(spec, pkg, str(com))
    assert os.path.isdir(pkg) and (com / "other-addon").is_dir()


@pytest.mark.parametrize("name", ["..", ".", "x/..", "a/b", ""])
def test_child_dir(tmp_path, name):
    with pytest.raises(SystemExit):
        make_package.child_dir(str(tmp_path), name)


def test_longest_id_that_loads_can_be_packaged():
    spec = Spec(data(livery={"id": "a" * 64}), PATH)
    assert make_package.package_name(spec) == "fnx-livery-" + "a" * 64
