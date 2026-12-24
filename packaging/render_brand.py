"""Regenerate platform artwork from the outlined Frost lockup.

Run with uv run --no-project --with skia-python --with pillow packaging/render_brand.py
The application and release builds only need the checked-in outputs.
"""

import re
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

import skia
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "docs/brand"
IOS = ROOT / "mobile/ios/App/Assets.xcassets"
WEB = ROOT / "src/contextdock"
KIT = ROOT / "packaging"
INK, IVORY = "#0D141B", "#F9F5EB"


def raster(svg, width, height):
    doc = skia.SVGDOM.MakeFromStream(skia.MemoryStream(svg.encode(), True))
    surface = skia.Surface(width * 3, height * 3)
    canvas = surface.getCanvas()
    canvas.clear(skia.ColorTRANSPARENT)
    size = doc.containerSize()
    canvas.scale(width * 3 / size.width(), height * 3 / size.height())
    doc.render(canvas)
    data = surface.makeImageSnapshot().encodeToData()
    with Image.open(BytesIO(bytes(data))) as image:
        return image.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)


def update(path, pattern, value):
    old = path.read_text("utf-8")
    new, count = re.subn(pattern, lambda m: m[1] + value, old)
    if count != 1:
        raise ValueError(f"Expected one artwork slot in {path}, got {count}")
    if new != old:
        path.write_text(new, "utf-8")


def render():
    lockup = (BRAND / "lockup.svg").read_text("utf-8")
    art = ET.fromstring(lockup)
    shape = art.find("{*}g/{*}path").attrib["d"]
    # Frost's source is centred on (0,0) with a 105-unit radius. Preserve the same
    # 3.385x scale used in its 1024px launcher master on a 128-unit Android canvas.
    if set(re.findall("[A-Za-z]", shape)) != set("MCQZ"):
        raise ValueError("Frost requires absolute M/C/Q/Z path data")
    path = re.sub(r"-?\d+(?:\.\d+)?", lambda m: f"{64 + float(m[0]) * 3.385 / 8:.4f}", shape)
    word = art.find("{*}path").attrib["d"]
    (BRAND / "lockup-ivory.svg").write_text(lockup.replace(INK, IVORY), "utf-8")
    title = "<title>ContextDock</title>"
    start = '<svg xmlns="http://www.w3.org/2000/svg"'
    letters = (
        f'{start} width="575" height="78" viewBox="0 -75 575 78">{title}'
        f'<path fill="{IVORY}" d="{word}"/></svg>'
    )
    text = raster(letters, 740, 100)
    text.save(WEB / "wordmark.png")
    text.save(IOS / "Wordmark.imageset/Wordmark.png")
    for page in (WEB / "dashboard.html", WEB / "personal.html", ROOT / "docs/index.html"):
        update(page, r'(data-frost="mark" d=")[^"]*', path)
        update(page, r'(data-frost="word" d=")[^"]*', word)
    update(ROOT / "mobile/android/res/drawable/status.xml", r'(android:pathData=")[^"]*', path)

    def icon(color, background=False, radius=29):
        tile = f'<rect width="128" height="128" rx="{radius}" fill="{INK}"/>' if background else ""
        return (
            f'{start} width="512" height="512" viewBox="0 0 128 128">\n{title}\n{tile}\n'
            f'<path id="dori" fill="{color}" fill-rule="evenodd" d="{path}"/>\n</svg>\n'
        )

    regular = icon(IVORY, True)
    for name, svg in [
        ("dori.svg", regular),
        ("dori-transparent.svg", icon(INK)),
        ("dori-white.svg", icon(IVORY)),
    ]:
        (BRAND / name).write_text(svg, "utf-8")
    raster(icon(INK), 1024, 1024).save(KIT / "release-dori-transparent.png")
    master = raster(regular, 1024, 1024)
    master.save(KIT / "release-dori.png")
    master.save(KIT / "dori.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    master.save(KIT / "dori.icns")
    square = raster(icon(IVORY, True, 0), 1024, 1024).convert("RGB")
    square.save(IOS / "AppIcon.appiconset/AppIcon.png")
    # Home-screen masks are added by the OS. Android notification badges use alpha only.
    raster(icon(IVORY), 96, 96).save(WEB / "frost-badge.png")
    for size, name in ((180, "touch"), (512, "maskable")):
        raster(icon(IVORY, True, 0), size, size).convert("RGB").save(WEB / f"frost-{name}.png")
    for size in (192, 512):
        raster(regular, size, size).save(WEB / f"icon-{size}.png")
    (IOS / "Dori.imageset/Dori.png").write_bytes((WEB / "icon-512.png").read_bytes())


if __name__ == "__main__":
    render()
