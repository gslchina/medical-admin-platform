"""HTTP coverage for activity-based sessions with an isolated, synthetic service."""

import re
import time
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest.mock import patch

from medical_admin import auth, server
from test_http import HttpWorkflow


ACTIVITY = '/api/auth/activity'
STATUS = '/api/auth/status'


class IdleSessionHttp(unittest.TestCase):
    request = HttpWorkflow.request
    tearDown = HttpWorkflow.tearDown

    def setUp(self):
        self.now = 100
        clock = SimpleNamespace(monotonic=lambda: self.now, time=time.time, sleep=time.sleep)
        for module in (auth, server):
            self.enterContext(patch.object(module, 'time', clock))
        HttpWorkflow.setUp(self)

    def assert_session(self, result, idle, absolute):
        self.assertTrue(result['authenticated'])
        self.assertEqual(
            result['session'],
            dict(idle_remaining_ms=idle * 1000, absolute_remaining_ms=absolute * 1000),
        )

    def assert_post_status(self, status, **request_args):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(ACTIVITY, **request_args)
        with caught.exception as response:
            self.assertEqual(response.code, status)

    def test_activity_renews_only_after_sixty_seconds_in_shared_session(self):
        self.now += 59
        self.assert_session(
            self.request(ACTIVITY, {}), auth.IDLE_SECONDS - 59, auth.MAX_SESSION_SECONDS - 59
        )
        self.now += 1
        self.assert_session(
            self.request(ACTIVITY, {}), auth.IDLE_SECONDS, auth.MAX_SESSION_SECONDS - 60
        )
        self.now += 30
        # Another client with the same cookie is still subject to the shared limit.
        cookie = next(cookie for cookie in self.cookies if cookie.name == auth.COOKIE)
        second_client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request(
            self.base + ACTIVITY,
            data=b'{}',
            headers={
                'Cookie': f'{cookie.name}={cookie.value}',
                'Content-Type': 'application/json',
                'X-App-Token': self.server.token,
            },
        )
        with second_client.open(request, timeout=5) as response:
            self.assertEqual(response.code, 200)
        self.assert_session(
            self.request(STATUS), auth.IDLE_SECONDS - 30, auth.MAX_SESSION_SECONDS - 90
        )
        self.now += 30
        self.assert_session(
            self.request(ACTIVITY, {}), auth.IDLE_SECONDS, auth.MAX_SESSION_SECONDS - 120
        )

    def test_status_does_not_renew_and_expired_session_cannot_be_revived(self):
        self.now += auth.IDLE_SECONDS - 1
        self.assert_session(
            self.request(STATUS), 1, auth.MAX_SESSION_SECONDS - auth.IDLE_SECONDS + 1
        )
        self.now += 1
        self.assert_post_status(401, body={})
        self.assertEqual(
            self.request(STATUS),
            dict(configured=True, authenticated=False, token=self.server.login_token),
        )

    def test_ordinary_http_and_static_access_do_not_renew_the_session(self):
        self.now += 300
        expected = (auth.IDLE_SECONDS - 300, auth.MAX_SESSION_SECONDS - 300)
        self.assertIn(b'id="content"', self.request('/'))
        self.assertTrue(self.request('/style.css'))
        self.assert_session(self.request(STATUS), *expected)
        state = self.request('/api/state')
        self.assertEqual(state['revision'], 0)
        self.assert_session(self.request(STATUS), *expected)
        saved = HttpWorkflow.add(self, '合成会话测试科室')
        self.assertEqual(saved['revision'], 1)
        self.assert_session(self.request(STATUS), *expected)
        self.now += auth.IDLE_SECONDS - 300
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request('/api/state')
        with caught.exception as response:
            self.assertEqual(response.code, 401)

    def test_activity_rechecks_expiry_after_reading_body(self):
        self.now += auth.IDLE_SECONDS - 1
        read = server.ClientStream.read

        def read_across_expiry(stream, size):
            raw = read(stream, size)
            self.now += 1
            return raw

        with patch.object(server.ClientStream, 'read', read_across_expiry):
            self.assert_post_status(401, body={})
        self.assertFalse(self.request(STATUS)['authenticated'])

    def test_absolute_limit_survives_repeated_activity(self):
        origin = self.now
        for elapsed in range(auth.IDLE_SECONDS - 1, auth.MAX_SESSION_SECONDS, auth.IDLE_SECONDS - 1):
            self.now = origin + elapsed
            self.assert_session(
                self.request(ACTIVITY, {}), auth.IDLE_SECONDS, auth.MAX_SESSION_SECONDS - elapsed
            )
        self.now = origin + auth.MAX_SESSION_SECONDS - 1
        self.assertEqual(self.request(ACTIVITY, {})['session']['absolute_remaining_ms'], 1000)
        self.now += 1
        self.assert_post_status(401, body={})

    def test_activity_requires_session_token_allowed_source_and_empty_payload(self):
        self.now += 61
        self.assert_post_status(403, body={}, token=False)
        self.assert_post_status(403, body={}, headers={'Origin': 'http://127.0.0.1:1'})
        self.assert_post_status(403, body={}, headers={'Host': '127.0.0.1:1'})
        self.assert_post_status(400, body={'unexpected': True})
        self.assert_session(
            self.request(STATUS), auth.IDLE_SECONDS - 61, auth.MAX_SESSION_SECONDS - 61
        )
        self.cookies.clear()
        self.assert_post_status(401, body={})

    def test_activity_leaves_business_revision_and_daily_backup_untouched(self):
        with self.store.connect() as conn:
            before = self.store.revision(conn)
        self.now += 61
        with patch.object(self.store, 'daily_backup') as backup:
            self.assert_session(
                self.request(ACTIVITY, {}, headers={'Origin': self.base}),
                auth.IDLE_SECONDS,
                auth.MAX_SESSION_SECONDS - 61,
            )
        backup.assert_not_called()
        with self.store.connect() as conn:
            self.assertEqual(self.store.revision(conn), before)

    def test_authenticated_status_and_bootstrap_keep_existing_contracts(self):
        status = self.request(STATUS)
        self.assert_session(status, auth.IDLE_SECONDS, auth.MAX_SESSION_SECONDS)
        self.assertTrue(status['configured'])
        self.assertEqual(status['token'], self.server.login_token)
        bootstrap = self.request('/api/bootstrap')
        self.assertEqual(bootstrap['session'], status['session'])
        self.assertEqual(bootstrap['token'], self.server.token)
        self.assertIn('people', bootstrap['schemas'])

    def test_lock_page_serves_native_login_form_with_fixed_draft_notice(self):
        self.cookies.clear()
        ordinary_login = self.request('/')
        self.assertEqual(ordinary_login, (server.STATIC / 'login.html').read_bytes())
        with self.opener.open(self.base + '/locked', timeout=5) as response:
            body = response.read().decode('utf-8')
            self.assertEqual(response.code, 200)
            self.assertEqual(response.headers.get_content_type(), 'text/html')
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertIn("script-src 'self'", response.headers['Content-Security-Policy'])
        self.assertIn('<form id="login-form" method="post" action="/auth/login" hidden>', body)
        self.assertRegex(body, r'<input id="password"[^>]* type="password"')
        notices = re.findall(r'<p\b[^>]*\bid="login-locked-notice"[^>]*>[^<]*</p>', body)
        self.assertEqual(len(notices), 1)
        notice = notices[0]
        self.assertIn('role="status"', notice)
        self.assertIn('class="login-description"', notice)
        self.assertIn('工作台已锁定。未提交的草稿已丢弃。', notice)
        self.assertEqual(body.replace(notice, '', 1).encode('utf-8'), ordinary_login)

        login_status = self.request(STATUS)
        self.assertFalse(login_status['authenticated'])
        url, workbench = HttpWorkflow.native_form(self, token=login_status['token'])
        self.assertEqual(url, self.base + '/')
        self.assertIn('id="content"', workbench)
        self.assertTrue(self.request(STATUS)['authenticated'])
