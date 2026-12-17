"""
Frontend'ning production build'ini (build/) 127.0.0.1:3000 da beradi.
React Router uchun: mavjud bo'lmagan yo'l (/home, /admin, ...) -> index.html.
index.html keshlanmaydi — yangi build darhol ko'rinadi.
"""
import functools
import http.server
import os
import sys

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                       os.path.join(os.path.dirname(__file__), "..", "build"))
PORT = int(os.getenv("PORT", "3000"))


class Handler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.exists(path) or (os.path.isdir(path) and
                                        not os.path.exists(os.path.join(path, "index.html"))):
            self.path = "/index.html"
        return super().send_head()

    def end_headers(self):
        if self.path.endswith((".html", "/")) or self.path == "/index.html":
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args):
        pass                     # har bir fayl uchun log yozilmasin


if not os.path.exists(os.path.join(ROOT, "index.html")):
    sys.exit("build/index.html yo'q — avval: npm run build")
http.server.ThreadingHTTPServer.allow_reuse_address = True
server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT),
                                         functools.partial(Handler, directory=ROOT))
print(f"Frontend: {ROOT} -> http://127.0.0.1:{PORT}", flush=True)
server.serve_forever()
