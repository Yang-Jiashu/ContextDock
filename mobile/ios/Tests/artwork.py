"""Check the iOS catalog slots and prevent stale in-app branding."""

import json
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

IOS = Path(__file__).resolve().parents[1]
ASSETS = IOS / "App" / "Assets.xcassets"
SHARED = IOS.parents[1] / "src/contextdock"


def check_slot(name, size, mode, rendering=None):
    folder = ASSETS / name
    catalog = json.loads((folder / "Contents.json").read_text())
    (slot,) = catalog["images"]
    assert slot["idiom"] == "universal"
    path = folder / slot["filename"]
    with Image.open(path) as image:
        assert image.format == "PNG" and image.size == size
        assert image.mode == mode
        if mode == "RGB":
            assert "transparency" not in image.info
            assert slot["platform"] == "ios" and slot["size"] == "1024x1024"
        else:
            assert catalog["properties"]["template-rendering-intent"] == rendering
        image.verify()
    return path


def check_launcher(path):
    # iOS requires a solid square. Compare against the shared Frost tile over ink
    # so the transparent, rounded corners do not affect the glyph comparison.
    with Image.open(SHARED / "icon-512.png") as shared, Image.open(path) as launcher:
        tile = Image.new("RGB", shared.size, (13, 20, 27))
        tile.paste(shared, mask=shared.getchannel("A"))
        delta = ImageChops.difference(tile, launcher.resize(tile.size))
        assert max(ImageStat.Stat(delta).mean) < 1, "iPhone launcher does not match Frost"


if __name__ == "__main__":
    check_launcher(check_slot("AppIcon.appiconset", (1024, 1024), "RGB"))
    logo = check_slot("Dori.imageset", (512, 512), "RGBA", "original")
    word = check_slot("Wordmark.imageset", (740, 100), "RGBA", "template")
    assert logo.read_bytes() == (SHARED / "icon-512.png").read_bytes()
    assert word.read_bytes() == (SHARED / "wordmark.png").read_bytes()
    print("iOS artwork checks passed")
