"""Keep the Starter bundle in sync with the Quickstart ZIP produced by CI."""

import hashlib
import importlib.util
import shutil
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "packaging" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


starter = load_script("release_starter")


@pytest.fixture
def quickstart(tmp_path):
    builder = load_script("build_quickstart")
    builder.ROOT = tmp_path
    for name in ("pyproject.toml", "LICENSE", "NOTICE", "examples/attention_demo.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    shutil.copytree(ROOT / "packaging/quickstart", tmp_path / "packaging/quickstart")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / f"contextdock-{starter.VERSION}-py3-none-any.whl").write_bytes(b"wheel")
    builder.build()
    return dist / f"{starter.PREFIX}-Quickstart.zip"


def test_starter_contains_complete_quickstart(quickstart, monkeypatch):
    dist = quickstart.parent
    (dist / f"{starter.PREFIX}-android-test.apk").write_bytes(b"apk")
    (dist / f"{starter.PREFIX}.zip").write_bytes(b"source")
    # CI runs the wheel tests without the release workflow's Markdown dependency.
    monkeypatch.setattr(
        starter, "article", lambda guide: "<p>Guide</p>" if guide else "<p>Agent</p>"
    )
    with zipfile.ZipFile(quickstart) as kit, zipfile.ZipFile(starter.build(dist)) as bundle:
        root = starter.PREFIX + "/"
        demo = root + "Computer/attention_demo.py"
        assert bundle.read(demo) == (ROOT / "examples/attention_demo.py").read_bytes()
        for name in kit.namelist():
            assert bundle.read(root + "Computer/" + name.split("/", 1)[1]) == kit.read(name)
        for title in ("Guide", "Agent"):
            manual = f"Personal-{title}.zh-CN.html"
            assert bundle.read(root + manual) == (dist / manual).read_bytes()
        checksums = bundle.read(root + "SHA256SUMS").decode().splitlines()
        assert len(checksums) == len(bundle.namelist()) - 1
        for line in checksums:
            digest, name = line.split("  ", 1)
            assert hashlib.sha256(bundle.read(root + name)).hexdigest() == digest


@pytest.mark.parametrize("missing_demo", [True, False])
def test_starter_rejects_incomplete_or_extra_files(quickstart, missing_demo):
    with zipfile.ZipFile(quickstart) as kit:
        files = {name: kit.read(name) for name in kit.namelist()}
    if missing_demo:
        del files[f"{quickstart.stem}/attention_demo.py"]
    else:
        files[f"{quickstart.stem}/unexpected.txt"] = b"extra"
    with zipfile.ZipFile(quickstart, "w") as kit:
        for name, data in files.items():
            kit.writestr(name, data)
    with pytest.raises(ValueError, match="Unexpected Quickstart filenames"):
        starter.build(quickstart.parent)
