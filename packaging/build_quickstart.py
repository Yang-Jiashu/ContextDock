"""Bundle the universal wheel and first-run launchers for all three platforms."""

import ast
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    folder = ROOT / "packaging/quickstart"
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    launch = folder / "launch.py"
    source = ast.parse(launch.read_text(encoding="utf-8"))
    if not any(
        isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "VERSION"
        and ast.literal_eval(node.value) == version
        for node in source.body
    ):
        sys.exit("Update the launcher to match the package version.")
    wheel = ROOT / "dist" / f"contextdock-{version}-py3-none-any.whl"
    demo = ROOT / "examples/attention_demo.py"
    assets = [wheel, launch, demo, folder / "README.md", ROOT / "LICENSE", ROOT / "NOTICE"]
    for script in ("Start-Windows.cmd", "Start-Linux.sh", "Start-macOS.command"):
        assets.append(folder / script)
    name = f"ContextDock-{version}-Quickstart"
    path = ROOT / "dist" / (name + ".zip")
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for asset in assets:
            info = zipfile.ZipInfo.from_file(asset, arcname=name + "/" + asset.name)
            info.create_system = 3
            mode = 0o100755 if asset.suffix in (".command", ".sh") else 0o100644
            info.external_attr = mode << 16
            data = asset.read_bytes()
            if asset.suffix in (".command", ".sh"):
                data = data.replace(b"\r\n", b"\n")
            elif asset.suffix == ".cmd":
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            out.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as check:
        assert not check.testzip()
        assert check.read(name + "/" + wheel.name) == wheel.read_bytes()
    print(path)


if __name__ == "__main__":
    build()
