"""Verify the HTTPS gateway contract entirely over temporary loopback sockets."""
import datetime
import http.client
import ipaddress
import json
import secrets
import ssl
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from qc_portal import auth, db, server


LOOPBACK = "127.0.0.1"


def tls_contexts(folder):
    """The temporary trust anchor belongs to this test's client only."""
    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key()
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "QC loopback test")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(subject).issuer_name(subject)
            .public_key(public).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(minutes=30))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address(LOOPBACK))]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]),
                           critical=False)
            .sign(private, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    chain = folder / "ephemeral.pem"
    chain.touch(mode=0o600, exist_ok=False)
    chain.write_bytes(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()) + pem)
    gateway = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    gateway.load_cert_chain(chain)
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.load_verify_locations(cadata=pem.decode("ascii"))
    return gateway, client


class LoopbackProxy(BaseHTTPRequestHandler):
    """Forward only this test's API requests to its single fixed local backend."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        headers = {k: self.headers[k] for k in (
            "Host", "Origin", "Content-Type", "Cookie", "X-CSRF-Token") if k in self.headers}
        body = self.rfile.read(int(self.headers["Content-Length"]))
        with closing(http.client.HTTPConnection(LOOPBACK, self.server.upstream, timeout=5)) as conn:
            conn.request("POST", self.path, body, headers)
            r = conn.getresponse()
            self.send_response(r.status)
            for k in ("Content-Type", "Content-Length", "Cache-Control", "Set-Cookie"):
                if r.getheader(k):
                    self.send_header(k, r.getheader(k))
            self.end_headers()
            self.wfile.write(r.read())


@contextmanager
def running(service):
    thread = threading.Thread(target=service.serve_forever, args=(.02,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        service.shutdown()
        thread.join()


class Gateway(unittest.TestCase):
    def test_trusted_tls_proxy_preserves_login_origin_and_workflow(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "synthetic.sqlite3"
            db.initialize(database)
            password = secrets.token_urlsafe(24)
            with closing(db.connect(database)) as conn:
                auth.bootstrap(conn, "demo", "合成医务科", password)
            tls, self.client = tls_contexts(root)
            self.assertTrue(self.client.check_hostname)
            self.assertEqual(self.client.verify_mode, ssl.CERT_REQUIRED)
            with ThreadingHTTPServer((LOOPBACK, 0), LoopbackProxy) as proxy:
                proxy.socket = tls.wrap_socket(proxy.socket, server_side=True)
                self.port = proxy.server_port
                self.origin = f"https://{LOOPBACK}:{self.port}"
                with server.make_server(database, port=0, origin=self.origin) as backend:
                    self.assertEqual(backend.server_address[0], LOOPBACK)
                    proxy.upstream = backend.server_port
                    with running(backend), running(proxy):
                        self.exercise(password)

    def post(self, action, payload, status=200, **headers):
        h = {"Content-Type": "application/json", "Origin": self.origin, **headers}
        with closing(http.client.HTTPSConnection(
                LOOPBACK, self.port, context=self.client, timeout=5)) as client:
            client.request("POST", "/api/" + action, json.dumps(payload), h)
            response = client.getresponse()
            data = json.loads(response.read())
            self.assertEqual(response.status, status, action)
            self.assertEqual(data["ok"], status == 200)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return data.get("data"), response.getheader("Set-Cookie")

    def exercise(self, password):
        login, header = self.post("login", dict(username="demo", password=password))
        self.assertEqual(login["user"]["role"], "office")
        cookie = SimpleCookie(header)["__Host-qc_session"]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertEqual(cookie["path"], "/")
        self.assertFalse(cookie["domain"])
        headers = {"Cookie": f"{cookie.key}={cookie.value}", "X-CSRF-Token": login["csrf"]}
        task = dict(mode="direct", kind="blood", month="2026-12", due="2026-12-30",
                    source="合成清单", rows=[dict(ref="DEMO-001", dept="模拟一科")])
        preview, _ = self.post("preview", task, **headers)
        task.update(fingerprint=preview["fingerprint"], seed=preview["settings"]["seed"])
        self.post("publish", task, 403, Cookie=headers["Cookie"])
        self.post("publish", task, 403, Origin=self.origin.replace("https:", "http:"), **headers)
        self.assertFalse(self.post("list", {"month": task["month"]}, **headers)[0]["rows"])
        saved, _ = self.post("publish", task, **headers)
        data, _ = self.post("list", {"month": task["month"]}, **headers)
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(data["rows"][0]["task"], saved["task"])
        self.assertEqual(data["rows"][0]["state"], "accepted")
        self.post("logout", {}, **headers)
        self.post("session", {}, 401, **headers)
