"""Loopback-only SMTP collector for the First Song demo and tests."""

import socketserver
import threading
from contextlib import contextmanager


@contextmanager
def smtp_sink(*, disconnect=False, refuse=None):
    """Local SMTP endpoint, optionally losing the final receipt or refusing one address."""
    deliveries = []

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(10)
            self.wfile.write(b"220 localhost ESMTP test\r\n")
            recipients = []
            while line := self.rfile.readline():
                cmd, _, arg = line.strip().partition(b" ")
                if cmd.upper() in (b"EHLO", b"HELO"):
                    reply = b"250 localhost"
                elif cmd.upper() == b"MAIL":
                    sender = arg.decode().split("<")[1].split(">")[0]
                    reply = b"250 Sender"
                elif cmd.upper() == b"RCPT":
                    recipient = arg.decode().split("<")[1].split(">")[0]
                    recipients.append(recipient)
                    reply = b"550 Denied" if recipient == refuse else b"250 Recipient"
                elif cmd.upper() == b"DATA":
                    self.wfile.write(b"354 End with dot\r\n")
                    data = bytearray()
                    while block := self.rfile.readline():
                        if block == b".\r\n":
                            break
                        data.extend(block[1:] if block.startswith(b"..") else block)
                    else:
                        return
                    deliveries.append((sender, tuple(recipients), bytes(data)))
                    if disconnect:
                        return
                    reply = b"250 Accepted"
                elif cmd.upper() == b"QUIT":
                    self.wfile.write(b"221 Bye\r\n")
                    return
                else:
                    reply = b"500 Unsupported"
                self.wfile.write(reply + b"\r\n")

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield (
                {"host": "127.0.0.1", "port": server.server_address[1], "mode": "loopback"},
                deliveries,
            )
        finally:
            server.shutdown()
            thread.join()
