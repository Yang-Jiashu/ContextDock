"""Loopback-only viewer. All state changes go through MCP or the CLI."""

import json
import sqlite3
from http.server import BaseHTTPRequestHandler
from importlib.resources import files

from .listener import AddressHTTPServer
from .store import Store
from .web_icons import web_icons


def make_server(store: Store, port: int = 8765) -> AddressHTTPServer:
    if not 0 <= port <= 65535:
        raise ValueError("Port must be in 0..65535")
    icons = web_icons()
    document = files("contextdock").joinpath("dashboard.html").read_bytes()

    class Board(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hosts = {f"{host}:{self.server.server_port}" for host in ("127.0.0.1", "localhost")}
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if host not in hosts or (origin and origin != "http://" + host):
                return self.send_error(403)
            if self.path == "/":
                payload, mime = document, "text/html; charset=utf-8"
            elif self.path in icons:
                payload, mime = icons[self.path]
            elif self.path == "/api/board":
                try:
                    data = store.read(limit=300, board=True)
                except sqlite3.Error:
                    return self.send_error(503)
                payload = json.dumps(data, ensure_ascii=False).encode()
                mime = "application/json; charset=utf-8"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(payload)

    return AddressHTTPServer(("127.0.0.1", port), Board)


def serve(store: Store, port: int):
    with make_server(store, port) as server:
        print(f"ContextDock · {store.project} · http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return
