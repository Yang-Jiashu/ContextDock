"""HTTP listeners bound to numeric addresses chosen by ContextDock."""

from http.server import ThreadingHTTPServer
from socketserver import TCPServer


class AddressHTTPServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer asks for a reverse DNS name even on 127.0.0.1. On macOS
        # this can block for 35 seconds before pairing becomes available.
        # These listeners only use the validated IP and the actual bound port.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
