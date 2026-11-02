"""Single local administrator; credentials are separate from business backups."""
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import time
from pathlib import Path

from .db import ValidationError

IDLE_SECONDS = 30 * 60
MAX_SESSION_SECONDS = 12 * 60 * 60
ITERATIONS = 600_000
COOKIE = 'medical_session'


class LoginRequired(Exception):
    pass


class RateLimited(Exception):
    pass


class Auth:
    # All access is serialized by the HTTP server's lock.
    def __init__(self, folder):
        self.path = Path(folder) / 'auth.json'
        self.credentials = None
        if self.path.exists():
            try:
                record = json.loads(self.path.read_text(encoding='utf-8'))
                if (record['version'] != 1 or record['iterations'] != ITERATIONS
                        or len(bytes.fromhex(record['salt'])) != 32
                        or len(bytes.fromhex(record['hash'])) != 32):
                    raise ValueError('Unsupported credentials')
                self.credentials = record
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError('登录配置损坏，请保留 auth.json 和数据目录并联系维护人员') from exc
        self.sessions = {}
        self.failures = 0
        self.blocked_until = 0

    @staticmethod
    def validate_password(password):
        if not isinstance(password, str) or not 10 <= len(password) <= 256:
            raise ValidationError('密码请使用 10 至 256 个字符')

    @staticmethod
    def digest(password, salt):
        return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), ITERATIONS).hex()

    def save_password(self, password):
        self.validate_password(password)
        salt = secrets.token_hex(32)
        record = dict(version=1, iterations=ITERATIONS, salt=salt, hash=self.digest(password, salt))
        # Atomic replacement prevents a crash from leaving a partial credential file.
        fd, name = tempfile.mkstemp(prefix='.auth-', dir=self.path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(record, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)
        self.credentials = record

    def setup(self, password):
        if self.credentials is not None:
            raise ValidationError('管理员密码已设置，请登录')
        self.save_password(password)
        return self.new_session()

    def verify(self, password):
        now = time.monotonic()
        if now < self.blocked_until:
            raise RateLimited('尝试次数过多，请稍后再试')
        valid = (isinstance(password, str) and len(password) <= 256 and self.credentials
                 and hmac.compare_digest(self.digest(password, self.credentials['salt']), self.credentials['hash']))
        if not valid:
            self.failures += 1
            if self.failures >= 5:
                self.blocked_until = now + min(300, 30 * 2 ** min(self.failures - 5, 4))
            raise LoginRequired('密码不正确')
        self.failures = 0
        self.blocked_until = 0

    def login(self, password):
        self.verify(password)
        return self.new_session()

    def new_session(self):
        now = time.monotonic()
        self.sessions = {key: value for key, value in self.sessions.items()
                         if now - value[0] < MAX_SESSION_SECONDS and now - value[1] < IDLE_SECONDS}
        # Bound memory even when many local browser sessions are opened.
        if len(self.sessions) >= 32:
            self.sessions.pop(next(iter(self.sessions)))
        token = secrets.token_urlsafe(32)
        self.sessions[token] = (now, now)
        return token

    def authenticated(self, token, touch=False):
        session = self.sessions.get(token)
        now = time.monotonic()
        if not session or now - session[0] >= MAX_SESSION_SECONDS or now - session[1] >= IDLE_SECONDS:
            self.sessions.pop(token, None)
            return False
        if touch:
            self.sessions[token] = (session[0], now)
        return True

    def logout(self, token):
        self.sessions.pop(token, None)

    def change_password(self, old_password, password):
        self.validate_password(password)
        try:
            self.verify(old_password)
        except LoginRequired as exc:
            raise ValidationError('当前密码不正确') from exc
        self.save_password(password)
        self.sessions.clear()
        return self.new_session()
