"""QC roles and local credentials. No desktop credentials or persisted sessions."""
import hashlib
import math
import re
import secrets
import sqlite3
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime


IDLE_SECONDS = 30 * 60
MAX_SESSION_SECONDS = 12 * 60 * 60
ITERATIONS = 600_000
FIELDS = "id,username,name,role,dept,active"
MANAGEMENT = {"users", "create_user", "set_active", "reset_password"}


class LoginRequired(Exception):
    pass


class RateLimited(Exception):
    pass


def init_schema(conn):
    # Avoid executescript, which would commit a caller's migration transaction.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('office','inspector','department')),
            dept TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            salt BLOB NOT NULL, digest BLOB NOT NULL, iterations INTEGER NOT NULL,
            auth_version INTEGER NOT NULL DEFAULT 1
        )""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS account_events(
            id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL,
            actor INTEGER NOT NULL REFERENCES users(id),
            action TEXT NOT NULL, target INTEGER NOT NULL REFERENCES users(id)
        )""")


def _event(conn, actor, action, target):
    conn.execute("INSERT INTO account_events(occurred_at,actor,action,target) VALUES(?,?,?,?)",
                 (datetime.now().astimezone().isoformat(), actor, action, target))


@contextmanager
def _write(conn):
    if conn.in_transaction:
        yield  # CLI bootstrap can be part of the caller's initialization transaction.
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _digest(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)


def _credentials(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128 or not password.strip():
        raise ValueError("密码请使用 12 至 128 个字符，不能全为空格")
    salt = secrets.token_bytes(32)
    return salt, _digest(password, salt, ITERATIONS), ITERATIONS


def _text(value, label, required=True):
    if not isinstance(value, str) or len(value) > 64 or not value.isprintable():
        raise ValueError(label + "格式无效，最多 64 个字符")
    if required and not value.strip():
        raise ValueError("请填写" + label)
    return value.strip()


def _username(value):
    name = _text(value, "账号")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name):
        raise ValueError("账号只允许英文、数字、点、下划线和短横线")
    return name


def _insert(conn, body):
    username = _username(body.get("username"))
    name = _text(body.get("name"), "姓名")
    role = body.get("role")
    if role not in ("office", "inspector", "department"):
        raise ValueError("请选择用户角色")
    dept = _text(body.get("dept", ""), "科室", role == "department")
    try:
        return conn.execute("""
            INSERT INTO users(username,name,role,dept,salt,digest,iterations)
            VALUES(?,?,?,?,?,?,?)""",
            (username, name, role, dept, *_credentials(body.get("password")))).lastrowid
    except sqlite3.IntegrityError as exc:
        raise ValueError("该账号已存在") from exc


def bootstrap(conn, username, name, password):
    """Create the first office user from a local trusted CLI, never via HTTP."""
    with _write(conn):
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise ValueError("已完成初始化，请使用现有医务科账号")
        uid = _insert(conn, dict(username=username, name=name, role="office", password=password))
        _event(conn, uid, "bootstrap", uid)
        return uid


def _set_password(conn, uid, password):
    conn.execute("""
        UPDATE users SET salt=?,digest=?,iterations=?,auth_version=auth_version+1
        WHERE id=?""", (*_credentials(password), uid))


@dataclass
class Session:
    uid: int
    version: int
    csrf: str
    start: float
    last: float

    def remaining(self, now):
        return min(self.start + MAX_SESSION_SECONDS, self.last + IDLE_SECONDS) - now


class Accounts:
    """A process-local registry, accessed under the HTTP server's request lock."""

    def __init__(self):
        self.sessions = {}
        self.failures = OrderedDict()
        self.dummy_salt = secrets.token_bytes(32)

    def _verify(self, conn, username, password):
        name = _username(username)
        key = name.lower()
        count, until = self.failures.get(key, (0, 0))
        now = time.monotonic()
        if now < until:
            raise RateLimited("尝试次数过多，请稍后重试")
        if now - until > 900:
            count = 0
        row = conn.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
        valid = isinstance(password, str) and 0 < len(password) <= 128
        digest = _digest(password if valid else "", row["salt"] if row else self.dummy_salt,
                         row["iterations"] if row else ITERATIONS)
        if not (row and row["active"] and valid and secrets.compare_digest(digest, row["digest"])):
            delay = min(300, 30 * 2 ** min(count - 4, 4)) if count >= 4 else 0
            self.failures[key] = count + 1, now + delay
            self.failures.move_to_end(key)
            if len(self.failures) > 4096:
                self.failures.popitem(last=False)
            raise LoginRequired("账号或密码不正确，或账号已停用")
        self.failures.pop(key, None)
        return row

    def _revoke(self, uid):
        self.sessions = {k: s for k, s in self.sessions.items() if s.uid != uid}

    def _issue(self, row):
        now = time.monotonic()
        self.sessions = {k: s for k, s in self.sessions.items() if s.remaining(now) > 0}
        previous = [k for k, s in self.sessions.items() if s.uid == row["id"]]
        if len(previous) >= 16:
            self.sessions.pop(previous[0])
        token = secrets.token_urlsafe(32)
        self.sessions[token] = Session(row["id"], row["auth_version"], secrets.token_urlsafe(32), now, now)
        return token

    def _check(self, conn, token, csrf, action):
        session = self.sessions.get(token)
        now = time.monotonic()
        if not session or session.remaining(now) <= 0:
            self.sessions.pop(token, None)
            raise LoginRequired("请重新登录")
        if action != "session" and not secrets.compare_digest(session.csrf.encode(), csrf.encode()):
            raise PermissionError("会话校验失败，请刷新后重试")
        row = conn.execute(
            f"SELECT {FIELDS},auth_version FROM users WHERE id=? AND active=1 AND auth_version=?",
            (session.uid, session.version)).fetchone()
        if not row:
            self.sessions.pop(token, None)
            raise LoginRequired("账号状态已更改，请重新登录")
        if action == "touch":
            session.last = now
        return dict(row)

    def _manage(self, conn, actor, action, body):
        if actor["role"] != "office":
            raise PermissionError("仅医务科可管理账号")
        if action == "users":
            return [dict(r) for r in conn.execute(f"SELECT {FIELDS} FROM users ORDER BY id")]
        with _write(conn):
            if action == "create_user":
                uid = _insert(conn, body)
            else:
                uid = body.get("id")
                if type(uid) is not int or not 0 < uid < 2**63 or uid == actor["id"]:
                    raise ValueError("请选择其他账号")
                if not conn.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
                    raise ValueError("账号不存在")
                if action == "set_active":
                    active = body.get("active")
                    if type(active) not in (int, bool) or active not in (0, 1):
                        raise ValueError("请指定启用或停用")
                    conn.execute("UPDATE users SET active=?,auth_version=auth_version+1 WHERE id=?",
                                 (active, uid))
                    action = "enable" if active else "disable"
                else:
                    _set_password(conn, uid, body.get("password"))
            _event(conn, actor["id"], action, uid)
            user = dict(conn.execute(f"SELECT {FIELDS} FROM users WHERE id=?", (uid,)).fetchone())
        self._revoke(uid)
        self.failures.pop(user["username"].lower(), None)
        return user

    def handle(self, conn, token, csrf, action, body, workflow):
        """Return (public response, replacement cookie or None). No passwords in events."""
        cookie = None
        if action == "login":
            user = self._verify(conn, body.get("username"), body.get("password"))
            self.sessions.pop(token, None)
            token = cookie = self._issue(user)
        else:
            user = self._check(conn, token, csrf, action)
            if action == "logout":
                self.sessions.pop(token)
                return {}, ""
            if action == "password":
                try:
                    self._verify(conn, user["username"], body.get("old"))
                except LoginRequired as exc:
                    raise ValueError("当前密码不正确") from exc
                with _write(conn):
                    _set_password(conn, user["id"], body.get("new"))
                    _event(conn, user["id"], action, user["id"])
                self._revoke(user["id"])
                user["auth_version"] += 1
                token = cookie = self._issue(user)
            elif action in MANAGEMENT:
                return self._manage(conn, user, action, body), None
            elif action not in ("session", "touch"):
                return workflow(conn, user, action, body), None
        session = self.sessions[token]
        return {"user": {k: user[k] for k in FIELDS.split(",")}, "csrf": session.csrf,
                "expiresIn": math.ceil(session.remaining(time.monotonic()))}, cookie
