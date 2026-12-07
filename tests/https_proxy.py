"""Loopback-only TLS terminator for disposable CI stacks (not deployment code)."""
import http.client
import os
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Proxy(BaseHTTPRequestHandler):
    def forward(self):
        upstream = http.client.HTTPConnection('127.0.0.1', 8787, timeout=30)
        headers = dict(self.headers)
        headers['X-Forwarded-Proto'] = 'https'
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        upstream.request(self.command, self.path, body, headers)
        result = upstream.getresponse()
        payload = result.read()
        self.send_response(result.status)
        for name, value in result.getheaders():
            if name.lower() not in {'transfer-encoding', 'connection', 'content-length'}:
                self.send_header(name, value)
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        upstream.close()

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = forward


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', 8843), Proxy)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(os.environ['VEYRA_TEST_CA'], os.environ['VEYRA_TEST_TLS_KEY'])
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()
