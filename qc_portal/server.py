"""Same-origin portal on IPv4 loopback, optionally behind a local TLS proxy."""
import json
import re
import threading
from contextlib import closing
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import auth, db


MAX_BODY = 8 * 1024 * 1024
ROOT = Path(__file__).resolve().parent
SHARED = ROOT.parent / "medical_admin" / "static"
ASSETS = {
    "/" + name: ROOT / "static" / name for name in (
        "index.html", "app.js", "app.css", "forms.js", "forms.css", "dispatch.js", "desk.js"
    )
}
ASSETS["/"] = ASSETS["/index.html"]
ASSETS["/style.css"] = SHARED / "style.css"
ASSETS["/login-hero.png"] = SHARED / "images" / "login-hero.png"
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".png": "image/png"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
       "form-action 'self'")


def _proxy_host(origin):
    # The configured origin is authoritative. Never infer it from X-Forwarded-*.
    if not isinstance(origin, str) or not re.fullmatch(
            r"https://[a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?/?", origin):
        raise ValueError("请设置院内 HTTPS 根地址，不含路径、参数或账号")
    parts = urlsplit(origin)
    if parts.port in (0, 8765) or any(
            not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
            for label in parts.hostname.split(".")):
        raise ValueError("HTTPS 主机名或端口无效")
    return parts.hostname + (f":{parts.port}" if parts.port not in (443, None) else "")


def _workflow(conn, user, action, body):
    from . import workflow
    return workflow.handle(conn, user, action, body)


def make_server(path, port=0, origin=None):
    """Proxy mode requires the public Host and Origin to be forwarded unchanged."""
    if type(port) is not int or not 0 <= port <= 65535 or port == 8765:
        raise ValueError("质控服务端口无效或已保留")
    host = _proxy_host(origin) if origin is not None else None
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.db_path = path
    server.snapshot_day = None
    server.lock = threading.Lock()
    server.accounts = auth.Accounts()
    server.host = host or f"127.0.0.1:{server.server_port}"
    server.origin = ("https://" if host else "http://") + server.host
    server.cookie_name = "__Host-qc_session" if host else f"qc_session_{server.server_port}"
    server.cookie_flags = ("; Secure; Path=/" if host else "; Path=/api/") + "; HttpOnly; SameSite=Strict"
    return server


def _unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("重复字段")
    return data


def _invalid_number(_):
    raise ValueError("无效数字")


class Handler(BaseHTTPRequestHandler):
    # One request per connection. A refused oversized body is never parsed again.
    timeout = 20
    server_version = "QC"
    sys_version = ""

    def log_message(self, fmt, *args):
        # Raw request paths and errors can contain confidential data.
        pass

    def send_error(self, code, message=None, explain=None):
        self._error(code, "请求格式或方法不支持")

    def _send(self, status, data, content_type="application/json; charset=utf-8", cookie=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if cookie is not None:
            value = f"{self.server.cookie_name}={cookie}{self.server.cookie_flags}"
            self.send_header("Set-Cookie", value if cookie else value + "; Max-Age=0")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _error(self, status, message):
        self._send(status, {"ok": False, "error": message})

    def _header(self, name):
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else ""

    def _valid_host(self):
        return self._header("Host").lower() == self.server.host

    def _token(self):
        try:
            cookie = SimpleCookie(self._header("Cookie")).get(self.server.cookie_name)
        except CookieError:
            return ""
        return cookie.value if cookie else ""

    def do_GET(self):
        if not self._valid_host():
            return self._error(403, "请求地址不符")
        asset = ASSETS.get(self.path)
        if asset is None or not asset.is_file() or asset.is_symlink():
            return self._error(404, "资源不存在")
        self._send(200, asset.read_bytes(), MIME[asset.suffix])

    do_HEAD = do_GET

    def do_POST(self):
        if not self._valid_host() or self._header("Origin") != self.server.origin:
            return self._error(403, "请求地址或来源不符")
        match = re.fullmatch(r"/api/([a-zA-Z][a-zA-Z0-9_-]{0,63})", self.path)
        if not match:
            return self._error(404, "接口不存在")
        if (self._header("Content-Type").partition(";")[0].strip().lower() != "application/json"
                or "Content-Encoding" in self.headers or "Transfer-Encoding" in self.headers):
            return self._error(415, "仅接受 JSON 请求")
        size = self._header("Content-Length")
        if not re.fullmatch(r"[0-9]{1,12}", size) or not int(size):
            return self._error(400, "请提供有效的请求长度")
        if int(size) > MAX_BODY:
            return self._error(413, "请求超过 8 MiB，请分批提交")
        raw = self.rfile.read(int(size))
        try:
            body = json.loads(raw.decode("utf-8"), parse_constant=_invalid_number,
                              object_pairs_hook=_unique_object)
            if len(raw) != int(size) or not isinstance(body, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self._error(400, "JSON 请求格式无效")
        try:
            # Serialize session validation with account changes and business writes.
            # Client uploads and socket writes occur outside the critical section.
            with self.server.lock, closing(db.connect(self.server.db_path)) as conn:
                if self.server.snapshot_day != db.now()[:10]:
                    self.server.snapshot_day = db.daily(self.server.db_path)
                data, cookie = self.server.accounts.handle(
                    conn, self._token(), self._header("X-CSRF-Token"), match[1], body, _workflow)
            self._send(200, {"ok": True, "data": data}, cookie=cookie)
        except auth.LoginRequired as exc:
            self._error(401, str(exc))
        except auth.RateLimited as exc:
            self._error(429, str(exc))
        except UnicodeError:
            self._error(400, "字符编码无效")
        except ValueError as exc:
            self._error(400, str(exc))
        except PermissionError:
            self._error(403, "无操作权限或会话校验失败")
        except RuntimeError as exc:
            self._error(409, str(exc))
        except (ConnectionError, TimeoutError):
            return
        except Exception:
            self._error(500, "请求未完成，请核对当前状态后重试")
