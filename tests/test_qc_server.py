"""Loopback only, one private synthetic database and random credentials per test."""
import http.client
import json
import secrets
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from qc_portal import auth, db, server


class PortalHTTP(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "synthetic.sqlite3"
        db.initialize(self.path)
        self.password = secrets.token_urlsafe(18)
        with closing(db.connect(self.path)) as conn:
            self.office = auth.bootstrap(conn, "office", "测试医务科", self.password)
        self.start()

    def start(self, origin=None):
        self.srv = server.make_server(self.path, origin=origin)
        thread = threading.Thread(target=self.srv.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.srv.shutdown)
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def request(self, action, body=None, session=None, status=200, **headers):
        method = "GET" if action.startswith("/") else "POST"
        h = {"Host": self.srv.host, "Origin": self.srv.origin, "Content-Type": "application/json"}
        if session:
            h.update({"Cookie": session["cookie"], "X-CSRF-Token": session["csrf"]})
        h.update(headers)
        with closing(http.client.HTTPConnection(*self.srv.server_address, timeout=10)) as client:
            payload = None if method == "GET" else json.dumps(body or {})
            client.request(method, action if method == "GET" else "/api/" + action, payload, h)
            response = client.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, action)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
            self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
            self.assertEqual(response.getheader("Referrer-Policy"), "same-origin")
            if method == "GET" and status == 200:
                return raw
            result = json.loads(raw)
            self.assertEqual(result["ok"], status == 200)
            if status != 200:
                self.assertIsInstance(result["error"], str)
                return result["error"]
            cookie = response.getheader("Set-Cookie")
            data = result["data"]
            if action in ("login", "password"):
                self.assertIn("HttpOnly", cookie)
                self.assertIn("SameSite=Strict", cookie)
                self.assertEqual("Secure" in cookie, self.srv.origin.startswith("https://"))
                self.assertTrue(data["csrf"])
                data["cookie"] = cookie.partition(";")[0]
            if action == "logout":
                self.assertIn("Max-Age=0", cookie)
            return data

    def login(self, username="office", password=None, status=200):
        return self.request("login", {"username": username, "password": password or self.password},
                            status=status)

    def test_bootstrap_and_administration(self):
        with closing(db.connect(self.path)) as conn:
            with self.assertRaises(ValueError):
                auth.bootstrap(conn, "admin", "管理员", self.password)
        self.request("create_user", status=401)
        admin = self.login()
        self.request("set_active", {"id": self.office, "active": False}, admin, 400)
        self.request("reset_password", {"id": self.office, "password": self.password}, admin, 400)
        spec = {"name": "合成科室", "username": "Team", "password": secrets.token_urlsafe(),
                "role": "department", "dept": "演示科"}
        self.request("create_user", {**spec, "dept": ""}, admin, 400)
        self.request("create_user", {**spec, "password": "短"}, admin, 400)
        user = self.request("create_user", spec, admin)
        self.request("create_user", {**spec, "username": "TEAM"}, admin, 400)
        self.assertEqual(user, self.request("users", session=admin)[1])
        self.assertEqual(set(user), {"id", "username", "role", "name", "dept", "active"})
        staff = self.login("team", spec["password"])
        for action in auth.MANAGEMENT:
            self.request(action, spec, staff, 403)
        self.request("set_active", {"id": user["id"], "active": 0}, admin)
        self.request("session", session=staff, status=401)
        self.login("team", spec["password"], 401)
        self.request("set_active", {"id": user["id"], "active": 1}, admin)
        self.request("session", session=staff, status=401)
        staff = self.login("team", spec["password"])
        updated = secrets.token_urlsafe()
        self.request("reset_password", {"id": user["id"], "password": updated}, admin)
        self.request("session", session=staff, status=401)
        self.login("team", updated)
        with closing(db.connect(self.path)) as conn:
            actions = [r[0] for r in conn.execute("SELECT action FROM account_events ORDER BY id")]
            self.assertEqual(actions, ["bootstrap", "create_user", "disable", "enable", "reset_password"])
            self.assertFalse(any(updated in row for row in conn.iterdump()))

    def test_role_identity_is_session_scoped(self):
        office = self.login()
        spec = {"name": "测试质控员", "username": "qc", "role": "inspector",
                "password": secrets.token_urlsafe(19)}
        user = self.request("create_user", spec, office)
        staff = self.login("qc", spec["password"])
        self.request("users", {"role": "office"}, staff, 403)
        self.request("users", session=office, status=403, **{"X-CSRF-Token": staff["csrf"]})
        with patch.object(server, "_workflow", return_value={}) as call:
            self.request("assigned", {"id": self.office}, staff)
            principal = call.call_args.args[1]
            self.assertEqual(principal["id"], user["id"])
            self.assertEqual(principal["role"], "inspector")
            self.assertEqual(set(principal), set(user) | {"auth_version"})
        self.request("logout", session=staff)
        self.request("session", session=staff, status=401)
        self.request("session", session=office)

    def test_change_password_replaces_sessions(self):
        first, second = self.login(), self.login()
        new = secrets.token_urlsafe(18)
        self.request("password", {"old": "", "new": new}, first, 400)
        changed = self.request("password", {"old": self.password, "new": new}, first)
        self.assertNotEqual(first["csrf"], changed["csrf"])
        for old in first, second:
            self.request("session", session=old, status=401)
        self.request("users", session=changed)
        self.login(status=401)
        self.login(password=new)

    def test_status_read_does_not_extend_session(self):
        with patch.object(auth, "time") as clock:
            clock.monotonic.return_value = 10
            session = self.login()
            clock.monotonic.return_value += auth.IDLE_SECONDS - 1
            self.assertEqual(self.request("session", session=session)["expiresIn"], 1)
            clock.monotonic.return_value += 1
            self.request("session", session=session, status=401)
            session = self.login()
            start = clock.monotonic.return_value
            for age in range(600, auth.MAX_SESSION_SECONDS, 600):
                clock.monotonic.return_value = start + age
                self.request("touch", session=session)
            clock.monotonic.return_value = start + auth.MAX_SESSION_SECONDS
            self.request("touch", session=session, status=401)

    def test_login_throttling(self):
        with patch.object(auth, "time") as clock:
            clock.monotonic.return_value = 10
            for _ in range(5):
                self.login("OFFICE", secrets.token_urlsafe(14), 401)
            self.login(status=429)
            clock.monotonic.return_value += 31
            self.login()

    def test_http_limits_and_assets(self):
        self.request("session", status=401)
        self.request("login", status=403, Origin="")
        self.request("session", status=403, Host="foreign.invalid")
        self.request("session", status=415, **{"Content-Type": "text/plain"})
        self.request("session", status=413, **{"Content-Length": str(server.MAX_BODY + 1)})
        self.request("/api/session", status=404)
        self.request("/auth.py", status=404)
        self.request("/style.css", status=403, Host="foreign.invalid")
        self.assertIn(b"--color-primary", self.request("/style.css"))
        self.assertTrue(self.request("/login-hero.png").startswith(b"\x89PNG"))
        with patch.object(server, "_workflow", side_effect=RuntimeError("请刷新")):
            self.request("edit", session=self.login(), status=409)
        with patch.object(server, "_workflow", side_effect=KeyError("private")):
            message = self.request("edit", session=self.login(), status=500)
            self.assertNotIn("private", message)

    def test_proxy_has_explicit_authority_and_new_process_has_no_sessions(self):
        old = self.login()
        for origin in ("http://example.test", "https://example.test/qc", "https://name@example.test"):
            with self.assertRaises(ValueError):
                server.make_server(self.path, origin=origin)
        self.start("https://qc.example.test:9443")
        self.assertEqual(self.srv.host, "qc.example.test:9443")
        self.request("session", session=old, status=401)
        self.request("login", status=403, Host="foreign.invalid",
                     **{"X-Forwarded-Host": self.srv.host})
        self.request("login", status=403, Origin="http://" + self.srv.host)
        secure = self.login()
        self.assertTrue(secure["cookie"].startswith("__Host-"))
        self.request("session", session=secure)
