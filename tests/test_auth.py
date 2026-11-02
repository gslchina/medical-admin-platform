import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from medical_admin.auth import Auth, LoginRequired, RateLimited, IDLE_SECONDS, MAX_SESSION_SECONDS
from medical_admin.db import ValidationError


class Authentication(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.auth = Auth(self.temp.name)
        self.password = 'private-test-password'

    def test_setup_hash_persistence_and_fail_closed(self):
        with self.assertRaises(ValidationError):
            self.auth.setup('short')
        self.assertFalse(self.auth.path.exists())
        token = self.auth.setup(self.password)
        self.assertTrue(self.auth.authenticated(token))
        self.assertNotIn(self.password, self.auth.path.read_text())
        with self.assertRaises(ValidationError):
            self.auth.setup('another-password')
        restarted = Auth(self.temp.name)
        self.assertFalse(restarted.authenticated(token))
        self.assertTrue(restarted.authenticated(restarted.login(self.password)))
        self.auth.path.write_text('{}')
        with self.assertRaises(RuntimeError):
            Auth(self.temp.name)

    def test_idle_and_absolute_timeout(self):
        with patch('medical_admin.auth.time.monotonic', return_value=100):
            token = self.auth.setup(self.password)
        with patch('medical_admin.auth.time.monotonic', return_value=100 + IDLE_SECONDS - 1):
            self.assertTrue(self.auth.authenticated(token))  # Status reads do not extend.
        with patch('medical_admin.auth.time.monotonic', return_value=100 + IDLE_SECONDS):
            self.assertFalse(self.auth.authenticated(token))
        with patch('medical_admin.auth.time.monotonic', return_value=100):
            token = self.auth.login(self.password)
        for elapsed in range(1000, MAX_SESSION_SECONDS, 1000):
            with patch('medical_admin.auth.time.monotonic', return_value=100 + elapsed):
                self.assertTrue(self.auth.authenticated(token, touch=True))
        with patch('medical_admin.auth.time.monotonic', return_value=100 + MAX_SESSION_SECONDS):
            self.assertFalse(self.auth.authenticated(token, touch=True))

    def test_wrong_password_throttled_and_recovers(self):
        self.auth.setup(self.password)
        with patch('medical_admin.auth.time.monotonic', return_value=100):
            for _ in range(5):
                with self.assertRaises(LoginRequired):
                    self.auth.login('wrong-password')
            with self.assertRaises(RateLimited):
                self.auth.login(self.password)
        with patch('medical_admin.auth.time.monotonic', return_value=131):
            self.assertTrue(self.auth.authenticated(self.auth.login(self.password)))

    def test_change_password_revokes_other_sessions(self):
        first = self.auth.setup(self.password)
        second = self.auth.login(self.password)
        before = json.loads(self.auth.path.read_text())
        with self.assertRaises(ValidationError):
            self.auth.change_password('incorrect', 'replacement-password')
        self.assertTrue(self.auth.authenticated(first))
        current = self.auth.change_password(self.password, 'replacement-password')
        self.assertFalse(self.auth.authenticated(first))
        self.assertFalse(self.auth.authenticated(second))
        self.assertTrue(self.auth.authenticated(current))
        self.assertNotEqual(before['salt'], json.loads(self.auth.path.read_text())['salt'])
        self.auth.logout(current)
        self.assertFalse(self.auth.authenticated(current))
