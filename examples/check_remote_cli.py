"""Check an installed CLI through verified loopback TLS without real agents or push."""

import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer

import httpx
from loopback_https import HOST, Proxy, certificate, running

from contextdock.listener import AddressHTTPServer


def verify(binary, root, port, origin):
    ca = root / "ca.pem"
    context = ssl.create_default_context(cafile=str(ca))
    env = dict(os.environ, SSL_CERT_FILE=str(ca), PYTHONUTF8="1")
    env.pop("PYTHONPATH", None)
    args = [
        str(binary),
        "--project",
        str(root),
        "--home",
        str(root / "state"),
        "--lang",
        "zh",
        "remote",
        "--edit",
        "--origin",
        origin,
        "--port",
        str(port),
    ]

    def phone():
        return httpx.Client(
            base_url=origin, headers={"Origin": origin}, verify=context, trust_env=False
        )

    def post(client, route, **data):
        return client.post("/api/" + route, json=data).raise_for_status().json()

    with subprocess.Popen(
        args, cwd=root, env=env, stdout=subprocess.PIPE, encoding="utf-8"
    ) as process:
        timer = Timer(65, process.kill)
        timer.start()
        try:
            codes = []
            for line in process.stdout:
                if match := re.search(r" (\d{5}) (\d{5})$", line):
                    codes.append("".join(match.groups()))
                if len(codes) == 2:
                    break
            assert len(set(codes)) == 2, "Remote HTTPS pairing did not start"
            with phone() as first, phone() as second:
                for client, code in zip((first, second), codes, strict=True):
                    assert client.get("/api/board").status_code == 401
                    assert post(client, "pair", code=code)["paired"]
                assert first.get("/sw.js").raise_for_status().content
                assert first.get("/").raise_for_status().content
                post(first, "handoff", body="交接测试", task_title="核对结果", request_id="sample")
                post(first, "disconnect")
                assert first.get("/api/board").status_code == 401
                board = second.get("/api/board").raise_for_status().json()
                assert board["tasks"][0]["title"] == "核对结果"
                assert board["phone"]["push_key"]
                post(second, "disconnect")
            assert process.wait(timeout=12) == 0
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()


def personal(binary, root, *, initial):
    """Check local auth and persistence across two real CLI runs."""
    args = [str(binary), "--home", str(root / "assistant test"), "--lang", "zh", "personal"]
    with subprocess.Popen(args, cwd=root, stdout=subprocess.PIPE, encoding="utf-8") as process:
        timer = Timer(30, process.kill)
        timer.start()
        try:
            link = next(
                (line.strip() for line in process.stdout if line.startswith("http://127.0.0.1:")),
                "",
            )
            origin, sep, code = link.partition("/#pair=")
            assert sep and re.fullmatch(r"[0-9]{10}", code)
            with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False) as tab:
                assert "personal.js" in tab.get("/").raise_for_status().text
                assert tab.get("/api/personal").status_code == 401
                key = (
                    tab.post("/api/pair", json={"code": code}).raise_for_status().json()["session"]
                )
                tab.headers["Authorization"] = "Bearer " + key
                snapshot = tab.get("/api/personal").raise_for_status().json()
                assert snapshot["isolated"] and snapshot["phone"]["local"]
                if initial:
                    assert not snapshot["memories"]
                    payload = {"body": "我偏好简短答复", "request_id": "one"}
                    tab.post("/api/personal/remember", json=payload).raise_for_status()
                else:
                    assert snapshot["memories"][0]["body"] == "我偏好简短答复"
                tab.post("/api/disconnect", json={}).raise_for_status()
            assert process.wait(timeout=12) == 0
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()


def check(binary):
    with TemporaryDirectory() as work, AddressHTTPServer((HOST, 0), Proxy) as proxy:
        root = Path(work)
        tls, _ = certificate(root)
        proxy.socket = tls.wrap_socket(proxy.socket, server_side=True)
        origin = f"https://{HOST}:{proxy.server_port}"
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            proxy.backend_port = sock.getsockname()[1]
        with running(proxy):
            verify(binary, root, proxy.backend_port, origin)
        personal(binary, root, initial=True)
        personal(binary, root, initial=False)
    print(
        f"Passed personal restart, loopback HTTPS, two-device pairing, handoff and sign-out checks for {binary.name}"
    )


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else shutil.which("contextdock")
    if not target:
        raise SystemExit("Install ContextDock or specify the path to your executable")
    check(Path(target).resolve(strict=True))
