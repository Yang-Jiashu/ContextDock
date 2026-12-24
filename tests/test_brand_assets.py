"""Keep shipped brand artwork consistent across app surfaces."""

import json
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from contextdock.web_icons import web_icons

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


def _silhouette(image, channel=0):
    # Compare visible ivory on dark tiles, or the alpha-only Android badge.
    coords = [int((i + 0.5) * image.width / 32) for i in range(32)]
    return {
        (x, y)
        for x, px in enumerate(coords)
        for y, py in enumerate(coords)
        if image.getpixel((px, py))[channel] >= 128
    }


def test_installable_icons_and_notification_mask():
    manifest = json.loads((WEB / "manifest.webmanifest").read_text("utf-8"))
    assert {(i["sizes"], i.get("purpose", "any")) for i in manifest["icons"]} == {
        ("192x192", "any"),
        ("512x512", "any"),
        ("512x512", "maskable"),
    }
    icons = web_icons(installable=True)
    with Image.open(ROOT / "packaging/release-dori.png") as reference:
        frost = _silhouette(reference)
    for size in (192, 512):
        assert icons[f"/icon-{size}.png"] == icons[f"/frost-{size}.png"]
    for icon in [*manifest["icons"], {"src": "/frost-touch.png", "sizes": "180x180"}]:
        assert icon["src"].startswith("/frost-")
        data, mime = icons[icon["src"]]
        assert mime == "image/png"
        with Image.open(BytesIO(data)) as png:
            assert f"{png.width}x{png.height}" == icon["sizes"]
            if icon.get("purpose") == "maskable" or png.width == 180:
                assert png.mode == "RGB"  # The OS applies the corner mask.
            # Allow for antialiased edge pixels at different resolutions.
            assert len(_silhouette(png) ^ frost) < 0.03 * 32**2
            assert png.getpixel((png.width // 2, png.height // 2))[:3] == (13, 20, 27)
            assert png.getpixel((png.width // 2, png.height // 4))[:3] == (249, 245, 235)
    with Image.open(BytesIO(icons["/frost-badge.png"][0])) as badge:
        assert badge.size == (96, 96) and badge.mode == "RGBA"
        assert len(_silhouette(badge, channel=3) ^ frost) < 0.03 * 32**2
        assert badge.getpixel((48, 48))[3] == badge.getpixel((0, 0))[3] == 0
        assert badge.getpixel((48, 24))[3] >= 245


def test_native_artwork():
    for name, asset in (("Dori", "icon-512.png"), ("Wordmark", "wordmark.png")):
        ios = IOS / f"{name}.imageset" / f"{name}.png"
        assert ios.read_bytes() == (WEB / asset).read_bytes()
    with Image.open(IOS / "AppIcon.appiconset/AppIcon.png") as icon:
        assert icon.mode == "RGB" and icon.size == (1024, 1024)
    with Image.open(ROOT / "packaging/dori.ico") as icon:
        assert {(16, 16), (32, 32), (256, 256)} <= icon.ico.sizes()
    with Image.open(ROOT / "packaging/dori.icns") as icon:
        assert icon.size == (1024, 1024)
