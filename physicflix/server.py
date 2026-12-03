"""server.py — Servidor local (127.0.0.1) que entrega a interface e a API.

Cada chamada da API precisa do cabeçalho X-PF-Token, gerado na abertura do
app. Como é um cabeçalho personalizado, outras páginas abertas no navegador
não conseguem chamar a API (o navegador bloqueia antes).
"""

import json
import mimetypes
import os
import secrets
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import config
from .library import LibError

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


def make_server(api, port=0):
    token = secrets.token_urlsafe(24)
    web_root = os.path.realpath(config.WEB_DIR)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/":
                path = "/index.html"
            full = os.path.realpath(os.path.join(web_root, path.lstrip("/")))
            if not full.startswith(web_root + os.sep) or not os.path.isfile(full):
                return self._send(404, b"not found", "text/plain")
            with open(full, "rb") as f:
                body = f.read()
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/"):
                ctype += "; charset=utf-8"
            self._send(200, body, ctype)

        def do_POST(self):
            path = urlparse(self.path).path
            if not path.startswith("/api/"):
                return self._send(404, b"{}")
            if self.headers.get("X-PF-Token") != token:
                return self._send(403, b'{"ok":false,"error":"token"}')
            name = path[5:]
            fn = getattr(api, name, None)
            if name.startswith("_") or not callable(fn):
                return self._send(404, b'{"ok":false,"error":"metodo"}')
            try:
                length = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(length) or b"{}")
                result = fn(*payload.get("args", []))
            except LibError as e:
                result = {"ok": False, "error": str(e)}
            except Exception as e:
                traceback.print_exc()
                result = {"ok": False, "error": f"Erro inesperado: {e}"}
            self._send(200, json.dumps(result, ensure_ascii=False, default=str).encode("utf-8"))

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/#t={token}"
    return httpd, url
