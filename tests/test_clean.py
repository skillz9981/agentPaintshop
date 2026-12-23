"""livery.py clean: lists by default, deletes only this livery's files, only when it is installed."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import livery  # noqa: E402
from livery_spec import load_spec  # noqa: E402

SPEC = os.path.join(ROOT, "specs", "examples", "lumen_a321.toml")


def put(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    work, com = tmp_path / "work", tmp_path / "Community"
    monkeypatch.setattr(livery, "WORK", str(work))
    monkeypatch.setenv("FCP_COMMUNITY", str(com))
    for d in ("build/lumen-a321", "preview/lumen-a321", "package/fnx-livery-lumen-a321", "build/other",
              "overlay/A321-abc", "overlay/A320-abc", "mesh/A321"):
        put(work / d / "f.bin")
    pkg = com / "fnx-livery-lumen-a321"
    put(pkg / "livery.cfg", b"abc")
    (pkg / "layout.json").write_text(json.dumps({"content": [{"path": "livery.cfg", "size": 3}]}))
    return load_spec(SPEC), work, pkg


def test_lists_only_by_default(setup):
    spec, work, _ = setup
    livery.clean(spec, overlays=True)
    assert (work / "build/lumen-a321").is_dir() and (work / "overlay/A321-abc").is_dir()


def test_deletes_only_this_livery(setup):
    spec, work, pkg = setup
    livery.clean(spec, yes=True)
    assert not (work / "build/lumen-a321").exists() and not (work / "package/fnx-livery-lumen-a321").exists()
    for keep in ("build/other", "overlay/A321-abc", "mesh/A321"):
        assert (work / keep / "f.bin").is_file()
    assert (pkg / "livery.cfg").is_file()


def test_overlays_only_for_the_type(setup):
    spec, work, _ = setup
    livery.clean(spec, overlays=True, yes=True)
    assert not (work / "overlay/A321-abc").exists() and (work / "overlay/A320-abc").is_dir()


@pytest.mark.parametrize("damage", ["missing", "incomplete"])
def test_refuses_without_a_good_install(setup, damage):
    spec, work, pkg = setup
    os.remove(pkg / ("layout.json" if damage == "missing" else "livery.cfg"))
    with pytest.raises(SystemExit):
        livery.clean(spec, yes=True)
    assert (work / "build/lumen-a321").is_dir()
