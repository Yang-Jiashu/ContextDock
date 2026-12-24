"""Public, fixed image routes shared by all three web servers."""

from importlib.resources import files


def web_icons(*, installable=False):
    # New URLs let homescreen and favicon caches distinguish Frost from the
    # former mark. Keep the existing PNG filenames used by Tk and packaging.
    assets = {
        "/frost-192.png": "icon-192.png",
        "/frost-touch.png": "frost-touch.png",
    }
    if installable:
        assets.update(
            {
                "/frost-512.png": "icon-512.png",
                "/frost-maskable.png": "frost-maskable.png",
                "/frost-badge.png": "frost-badge.png",
            }
        )
    root = files("contextdock")
    icons = {url: (root.joinpath(name).read_bytes(), "image/png") for url, name in assets.items()}
    icons["/favicon.ico"] = icons["/frost-192.png"]
    if installable:
        # Running workers and older installations can still request these.
        for size in (192, 512):
            icons[f"/icon-{size}.png"] = icons[f"/frost-{size}.png"]
    return icons
