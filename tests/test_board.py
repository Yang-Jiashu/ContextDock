import json
from http.client import HTTPConnection
from threading import Thread

from contextdock.board import make_server
from contextdock.store import Store


def test_loopback_board(tmp_path):
    store = Store(tmp_path, "test", home=tmp_path / "local")
    with make_server(store, 0) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def request(path, method="GET", headers=None):
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                client.request(method, path, headers=headers or {})
                response = client.getresponse()
                return response.status, response.read(), response.headers
            finally:
                client.close()

        try:
            assert server.server_address[0] == "127.0.0.1"
            store.write("接手 <tag>")
            status, body, headers = request("/")
            assert status == 200 and b"ContextDock" in body and b"<tag>" not in body
            assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
            assert "img-src 'self'" in headers["Content-Security-Policy"]
            assert b'href="/frost-192.png"' in body and b'href="/frost-touch.png"' in body
            for icon in ("/frost-192.png", "/frost-touch.png", "/favicon.ico"):
                status, image, metadata = request(icon)
                assert status == 200 and image.startswith(b"\x89PNG")
                assert metadata["Content-Type"] == "image/png"
                assert metadata["Cache-Control"] == "no-store"
                assert request(icon, headers={"Host": "wrong.invalid"})[0] == 403
            status, body, headers = request("/api/board")
            assert status == 200 and headers["Cache-Control"] == "no-store"
            assert json.loads(body)["notes"][0]["body"] == "接手 <tag>"
            assert request("/api/board", "POST")[0] not in range(200, 300)
            assert request("/api/board", headers={"Host": "wrong.invalid"})[0] == 403
            assert request("/api/board", headers={"Origin": "http://wrong.invalid"})[0] == 403
            assert request("/no-route")[0] == 404
        finally:
            server.shutdown()
            worker.join(timeout=3)
