"""Temporary HTTP endpoint for validating N6 traversal."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import sys


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/n6":
            self.send_error(404)
            return
        body = json.dumps({"probe": "mec-n6", "source": self.client_address[0]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


HTTPServer(("0.0.0.0", int(sys.argv[1])), Handler).serve_forever()
