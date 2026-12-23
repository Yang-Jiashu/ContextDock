"""Keep shipped brand artwork consistent across app surfaces."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "docs/brand"
WEB = ROOT / "src/contextdock"
IOS = ROOT / "mobile/ios/App/Assets.xcassets"


@pytest.mark.parametrize(
    "page", [WEB / "dashboard.html", WEB / "personal.html", ROOT / "docs/index.html"]
)
def test_html_uses_frost_outlines(page):
    symbol = ET.parse(BRAND / "dori.svg").find("{*}path").attrib["d"]
    word = ET.parse(BRAND / "lockup.svg").find("{*}path").attrib["d"]
    html = page.read_text("utf-8")
    assert f'data-frost="mark" d="{symbol}"' in html
    assert f'data-frost="word" d="{word}"' in html


def test_native_and_installable_artwork():
    manifest = json.loads((WEB / "manifest.webmanifest").read_text("utf-8"))
    assert {item["sizes"] for item in manifest["icons"]} == {"192x192", "512x512"}
    for icon in manifest["icons"]:
        with Image.open(WEB / icon["src"].lstrip("/")) as png:
            assert f"{png.width}x{png.height}" == icon["sizes"]
            assert png.getpixel((png.width // 2, png.height // 2)) == (13, 20, 27, 255)
            assert png.getpixel((png.width // 2, png.height // 4)) == (249, 245, 235, 255)
    for name, asset in (("Dori", "icon-512.png"), ("Wordmark", "wordmark.png")):
        ios = IOS / f"{name}.imageset" / f"{name}.png"
        assert ios.read_bytes() == (WEB / asset).read_bytes()
    with Image.open(IOS / "AppIcon.appiconset/AppIcon.png") as icon:
        assert icon.mode == "RGB" and icon.size == (1024, 1024)
    with Image.open(ROOT / "packaging/dori.ico") as icon:
        assert {(16, 16), (32, 32), (256, 256)} <= icon.ico.sizes()
    with Image.open(ROOT / "packaging/dori.icns") as icon:
        assert icon.size == (1024, 1024)
