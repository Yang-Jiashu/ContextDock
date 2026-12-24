"""Exercise the Java client against a disposable, loopback-only desktop. No model calls."""

import os
import ssl
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "src")]

from loopback_https import HOST, Proxy, running

from contextdock import attention, personal
from contextdock.assistant import workspace
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def check_theme():
    """Check launcher parity and readable text on both light and accent surfaces."""
    theme = ET.parse(APP / "res/values/styles.xml")
    colors = {node.get("name"): node.text for node in theme.findall("color")}
    android = "{http://schemas.android.com/apk/res/android}"
    application = ET.parse(APP / "AndroidManifest.xml").find("application")
    assert application.get(android + "icon") == "@drawable/logo"
    for folder in ("drawable", "drawable-v33"):
        icon = ET.parse(APP / "res" / folder / "logo.xml")
        assert icon.find("background").get(android + "drawable") == "@color/ink"
        foreground = icon.find("foreground/inset")
        assert foreground.get(android + "drawable") == "@drawable/dori"
        if folder == "drawable-v33":
            mono = icon.find("monochrome/inset")
            assert mono.get(android + "drawable") == "@drawable/status"
            assert mono.get(android + "inset") == foreground.get(android + "inset")
    artwork = ET.parse(ROOT / "docs/brand/dori.svg")
    assert colors["ink"].lower() == artwork.find("{*}rect").get("fill").lower()
    assert colors["ivory"].lower() == artwork.find("{*}path").get("fill").lower()
    glyph = ET.parse(APP / "res/drawable/status.xml")
    assert glyph.find("path").get(android + "fillType") == "evenOdd"
    assert glyph.find("path").get(android + "pathData") == artwork.find("{*}path").get("d")

    def luminance(rgb):
        def linear(channel):
            v = int(channel, 16) / 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

        red, green, blue = (linear(rgb[i : i + 2]) for i in (1, 3, 5))
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    night = ET.parse(APP / "res/values-night/styles.xml")
    dark = colors | {node.get("name"): node.text for node in night.findall("color")}
    for palette in (colors, dark):
        for fg, bg in [
            ("ink", "amber"),
            ("ink", "ivory"),
            ("text", "line"),
            *((fg, bg) for fg in ("text", "muted", "sage", "alert") for bg in ("fog", "paper")),
        ]:
            a, b = sorted([luminance(palette[bg]), luminance(palette[fg])])
            ratio = (b + 0.05) / (a + 0.05)
            assert ratio >= 4.5, (fg, bg, ratio)


def main(tmp):
    source = APP / "src/io/github/yangjiashu/contextdock"
    jar = os.environ["JSON_JAR"]
    subprocess.run(
        [
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-encoding",
            "UTF-8",
            "-cp",
            jar,
            "-d",
            tmp,
            *(
                source / f"{n}.java"
                for n in (
                    "AgentChoice",
                    "Client",
                    "Endpoint",
                    "Changes",
                    "EventDraft",
                    "Timing",
                    "Watch",
                )
            ),
            APP / "tests/ProtocolTest.java",
        ],
        check=True,
    )
    host = "desktop.demo.ts.net"
    hosts = tmp / "hosts"
    hosts.write_text(f"{HOST} {host}\n")
    cert, key, trust = tmp / "cert.pem", tmp / "key.pem", tmp / "trust.p12"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-nodes",
            "-keyout",
            key,
            "-out",
            cert,
            "-days",
            "1",
            "-subj",
            f"/CN={host}",
            "-addext",
            f"subjectAltName=DNS:{host}",
        ],
        check=True,
    )
    subprocess.run(
        [
            "keytool",
            "-importcert",
            "-noprompt",
            "-keystore",
            trust,
            "-storepass",
            "changeit",
            "-file",
            cert,
            "-alias",
            "local",
        ],
        check=True,
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    store = workspace(None, tmp)
    memory = personal.remember(store, body="合同以纸质原件为准", request_id="proof")
    for title, year in (("稍后", 2001), ("合同回签", 2000), ("发票确认", 2000)):
        attention.create(
            store,
            intent=title,
            expectation="收到确认",
            check_at=f"{year}-01-01T00:00:00Z",
            request_id=title,
            memory={"id": memory["id"], "revision": 1} if title == "合同回签" else None,
        )
    worker = Store(store.root, "codex", home=store.path.parent, isolated=True)
    reviewer = Store(store.root, "review", home=store.path.parent, isolated=True)
    providers = {
        engine: Store(store.root, f"team-{engine}", home=store.path.parent, isolated=True)
        for engine in ("dsh", "deepseek", "api", "codex", "claude")
    }

    class TestProxy(Proxy):
        def do_POST(self):
            if self.path == "/api/personal/redirect":
                self.send_response(307)
                self.send_header("Location", "/api/disconnect")
                self.end_headers()
                return
            super().do_POST()

        def do_GET(self):
            # Drive the same planner as the desktop loop and return deterministic worker replies.
            backend.planner.tick()
            for agent in (worker, reviewer, *providers.values()):
                job = agent.claim_dispatch()
                if job:
                    agent.change_task(job["task"]["id"], "finish", f"answer-{agent.agent}")
            super().do_GET()

    with (
        ThreadingHTTPServer((HOST, 0), TestProxy) as proxy,
        _lease(worker, "codex"),
        _lease(reviewer, "stdio"),
        ExitStack() as leases,
    ):
        for engine, agent in providers.items():
            model = SimpleNamespace(name=f"example.invalid · {engine}-test", digest="a" * 64)
            leases.enter_context(_lease(agent, engine, model=model))
        origin = f"https://{host}:{proxy.server_port}"
        proxy.socket = tls.wrap_socket(
            proxy.socket, server_side=True, do_handshake_on_connect=False
        )
        with make_remote_server(store, origin, edit=True, personal=True) as backend:
            proxy.backend_port = backend.server_port
            with running(proxy), running(backend):
                subprocess.run(
                    [
                        "java",
                        f"-Djavax.net.ssl.trustStore={trust}",
                        "-Djavax.net.ssl.trustStorePassword=changeit",
                        f"-Djdk.net.hosts.file={hosts}",
                        "-Dsun.net.http.allowRestrictedHeaders=true",
                        "-cp",
                        f"{tmp}{os.pathsep}{jar}",
                        "io.github.yangjiashu.contextdock.ProtocolTest",
                        origin,
                    ],
                    check=True,
                    input=backend.codes[0] + "\n",
                    text=True,
                    timeout=30,
                )
                assert not backend.sessions
                assert not backend.planner._plans


if __name__ == "__main__":
    check_theme()
    with tempfile.TemporaryDirectory() as work:
        main(Path(work))
