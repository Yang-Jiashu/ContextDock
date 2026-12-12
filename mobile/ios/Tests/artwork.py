"""Check the iOS catalog slots and prevent stale in-app branding."""

import json
from pathlib import Path

from PIL import Image

IOS = Path(__file__).resolve().parents[1]
ASSETS = IOS / "App" / "Assets.xcassets"


def check_slot(name, size, mode):
    folder = ASSETS / name
    (slot,) = json.loads((folder / "Contents.json").read_text())["images"]
    assert slot["idiom"] == "universal"
    path = folder / slot["filename"]
    with Image.open(path) as image:
        assert image.format == "PNG" and image.size == (size, size)
        assert image.mode == mode
        if mode == "RGB":
            assert "transparency" not in image.info
            assert slot["platform"] == "ios" and slot["size"] == "1024x1024"
        image.verify()
    return path


if __name__ == "__main__":
    check_slot("AppIcon.appiconset", 1024, "RGB")
    logo = check_slot("Dori.imageset", 512, "RGBA")
    shared = IOS.parents[1] / "src" / "contextdock" / "icon-512.png"
    assert logo.read_bytes() == shared.read_bytes(), "Sync the iOS logo with the shared icon"
    print("iOS artwork checks passed")
