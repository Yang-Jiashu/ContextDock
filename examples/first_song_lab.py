"""Local-only recipient, inbound exporters and private calendar endpoint for the replay."""

import hashlib
import smtplib
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def receive(collector, sender, raw):
    transport, deliveries = collector
    assert transport["host"] == "127.0.0.1"
    with smtplib.SMTP("127.0.0.1", transport["port"], timeout=10) as client:
        client.sendmail(sender, ["lin@example.test"], raw)
    received = deliveries[-1][2]
    if received != raw:
        raise AssertionError("Incoming message changed in transit")
    return received


def reply(root, collector, at, sender, reference, answer):
    mail = EmailMessage(policy=policy.SMTP)
    mail["From"] = sender
    mail["To"] = "lin@example.test"
    mail["In-Reply-To"] = reference
    mail["Subject"] = "Re: 项目周会"
    mail.set_content(answer)
    raw = receive(collector, sender, mail.as_bytes())
    when = datetime.fromisoformat(at).astimezone(UTC).strftime("%Y%m%d%H%M%S")
    (root / "replies" / f"{when}-{len(collector[1])}.eml").write_bytes(raw)


@contextmanager
def webdav(data):
    state = {"calendar": data, "puts": 0}

    class Calendar(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        @property
        def etag(self):
            return '"' + hashlib.sha256(state["calendar"]).hexdigest() + '"'

        def do_GET(self):
            self.send_response(200)
            self.send_header("ETag", self.etag)
            self.send_header("Content-Length", str(len(state["calendar"])))
            self.end_headers()
            self.wfile.write(state["calendar"])

        def do_PUT(self):
            if self.headers.get("If-Match") != self.etag:
                self.send_error(412)
                return
            state["calendar"] = self.rfile.read(int(self.headers["Content-Length"]))
            state["puts"] += 1
            self.send_response(204)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Calendar) as server:
        t = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        t.start()
        try:
            yield (
                {
                    "CONTEXTDOCK_CALENDAR_URL": f"http://127.0.0.1:{server.server_port}/local.ics",
                    "CONTEXTDOCK_CALENDAR_USER": "simulation",
                    "CONTEXTDOCK_CALENDAR_PASSWORD": "local-fixture",
                },
                state,
            )
        finally:
            server.shutdown()
            t.join()
