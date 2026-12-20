"""Exercise idle-session warnings and locking in a synthetic Chromium workspace."""
from datetime import timedelta
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from playwright.sync_api import Error as PlaywrightError, expect

import browser_workflow as bw
import medical_admin.auth as auth_module
import medical_admin.server as server_module
from medical_admin.db import Store
from phase0_support import NOW, login, synthetic_server


class IdleSessionBrowser(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix='phase1b-session-'))
        self.seconds = 100_000.0
        clock = SimpleNamespace(monotonic=lambda: self.seconds, time=time.time, sleep=time.sleep)
        self.enterContext(patch.object(auth_module, 'time', clock))
        self.enterContext(patch.object(server_module, 'time', clock))
        store = Store(Path(tmp) / 'synthetic.sqlite3')
        self.server, self.url = self.enterContext(synthetic_server(store))
        self.assertNotEqual(self.server.server_port, 8765)
        self.context = self.browser.new_context(
            viewport={'width': 1440, 'height': 1050}, has_touch=True,
            timezone_id='Asia/Shanghai', locale='zh-CN',
        )
        self.addCleanup(self.context.close)
        self.context.route('**/*', lambda route: (
            route.continue_() if route.request.url.startswith(self.url + '/') else route.abort()
        ))
        self.page = self.context.new_page()
        self.page.set_default_timeout(5000)
        self.page_errors = []
        self.page.on('pageerror', lambda error: self.page_errors.append(str(error)))
        self.page.clock.install(time=NOW)
        self.page.clock.pause_at(NOW + timedelta(seconds=1))
        self.activity_urls = []
        self.page.on('request', lambda request: self.activity_urls.append(request.url)
                     if request.url == self.url + '/api/auth/activity' else None)
        self.page.goto(self.url)
        login(self.page)
        expect(self.page.locator('.cockpit-secondary > section')).to_have_count(3)

    def tearDown(self):
        self.assertEqual(self.page_errors, [])

    def advance(self, seconds):
        self.seconds += seconds
        self.page.clock.fast_forward(seconds * 1000)

    def continue_session(self, action):
        with self.page.expect_response(self.url + '/api/auth/activity') as observed:
            action()
        response = observed.value
        self.assertEqual(response.status, 200)
        return response.json()['session']

    def expect_lock(self):
        expect(self.page).to_have_url(self.url + '/locked')
        expect(self.page.locator('#password')).to_be_visible()
        expect(self.page.locator('#login-submit')).to_be_enabled()
        notice = self.page.locator('#login-locked-notice')
        expect(notice).to_be_visible()
        expect(notice).to_have_attribute('role', 'status')
        expect(notice).to_have_text('工作台已锁定。未提交的草稿已丢弃。')
        expect(self.page.get_by_role('link', name='重新登录', exact=True)).to_have_count(0)
        expect(self.page.locator('.cockpit-secondary, #editor, #utility')).to_have_count(0)

    def test_idle_warning_continue_and_lock(self):
        self.advance(28 * 60 + 2)
        banner = self.page.locator('#session-warning')
        expect(banner).to_be_visible()
        expect(banner).to_contain_text('即将锁定')
        self.assertEqual(self.activity_urls, [])

        path = self.url + '/api/auth/activity'
        previous = self.session_times()
        self.page.route(path, lambda route: route.fulfill(status=503, body='{}'), times=1)
        with self.page.expect_response(path) as unavailable:
            self.page.keyboard.press('ArrowLeft')
        self.assertEqual(unavailable.value.status, 503)
        self.assertEqual(self.session_times(), previous)
        expect(banner).to_be_visible()

        button = self.page.locator('#session-continue')
        expect(button).to_be_visible()
        button.focus()
        remaining = self.continue_session(lambda: self.page.keyboard.press('Enter'))
        self.assertEqual(remaining['idle_remaining_ms'], 30 * 60 * 1000)
        expect(banner).to_be_hidden()

        self.advance(30 * 60 + 2)
        self.expect_lock()
        self.assertEqual(len(self.activity_urls), 2)

    def test_trusted_input_renews_but_poll_and_synthetic_events_do_not(self):
        original = self.session_times()
        self.advance(61)
        with self.page.expect_response(self.url + '/api/auth/status') as status:
            self.page.evaluate("""() => {
                document.body.dispatchEvent(new KeyboardEvent('keydown', {key:'A', bubbles:true}));
                document.body.dispatchEvent(new PointerEvent('pointerdown', {pointerType:'mouse', bubbles:true}));
                document.body.dispatchEvent(new TouchEvent('touchstart', {bubbles:true}));
                window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
            }""")
        self.assertTrue(status.value.json()['authenticated'])
        self.assertEqual(self.session_times(), original)
        self.assertEqual(self.activity_urls, [])
        expect(self.page.locator('#session-review')).to_be_hidden()

        self.continue_session(lambda: self.page.keyboard.press('ArrowLeft'))
        keyboard_touch = self.session_times()
        self.assertEqual(keyboard_touch[1], self.seconds)
        self.page.mouse.click(4, 1000)
        self.page.touchscreen.tap(4, 1000)
        self.assertEqual(self.session_times(), keyboard_touch)

        self.advance(27 * 60)
        expect(self.page.locator('#session-review')).to_be_hidden()
        self.continue_session(lambda: self.page.mouse.click(4, 1000))
        self.assertEqual(self.session_times()[1], self.seconds)
        self.advance(4 * 60)
        expect(self.page.locator('#session-review')).to_be_hidden()
        self.continue_session(lambda: self.page.touchscreen.tap(4, 1000))
        self.assertEqual(self.session_times()[1], self.seconds)
        self.assertGreater(self.seconds - original[0], 30 * 60)
        self.assertEqual(len(self.activity_urls), 3)
        expect(self.page.locator('.cockpit-secondary > section')).to_have_count(3)
        expect(self.page.locator('#session-warning')).to_be_hidden()

    def test_resume_warns_at_absolute_deadline_without_renewing(self):
        absolute_remaining = 110
        with self.server.lock:
            self.server.auth.sessions[self.session_cookie()] = (
                self.seconds - auth_module.MAX_SESSION_SECONDS + absolute_remaining,
                self.seconds - 61,
            )
        before = self.session_times()
        with self.page.expect_response(self.url + '/api/auth/status') as status:
            self.page.evaluate(
                "window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))"
            )
        self.assertEqual(status.value.json()['session']['absolute_remaining_ms'],
                         absolute_remaining * 1000)
        warning = self.page.locator('#session-warning')
        expect(warning).to_be_visible()
        expect(warning).to_contain_text('重新登录')
        self.assertEqual(self.session_times(), before)
        self.assertEqual(self.activity_urls, [])

        self.advance(absolute_remaining + 2)
        self.expect_lock()

    def test_medical_warning_accessible_in_dirty_editor_and_lock_discards_draft(self):
        self.page.locator('#nav a[href="#departments"]').click()
        self.page.locator('#department-directory-body [data-go="data/departments"]').click()
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('科室管理')
        self.page.locator('#actions [data-new="departments"]').click()
        draft = self.page.locator('#editor [name="name"]')
        draft.fill('合成未保存科室')
        expect(draft).to_be_focused()
        self.advance(28 * 60 + 2)
        expect(self.page.locator('#editor #session-warning')).to_be_visible()
        expect(draft).to_have_value('合成未保存科室')
        expect(draft).to_be_focused()
        self.page.locator('#session-continue').focus()
        self.continue_session(lambda: self.page.keyboard.press('Enter'))
        expect(draft).to_have_value('合成未保存科室')
        expect(self.page.locator('#session-warning')).to_be_hidden()
        expect(draft).to_be_focused()

        dialogs = self.deny_browser_dialogs()
        self.advance(30 * 60 + 2)
        self.expect_lock()
        self.assertEqual(dialogs, [])
        expect(self.page.get_by_text('合成未保存科室')).to_have_count(0)

        password = self.page.locator('#password')
        password.fill('phase0-synthetic-password')
        with self.page.expect_request(
            lambda request: request.url == self.url + '/auth/login' and request.method == 'POST'
        ):
            password.press('Enter')
        expect(self.page).to_have_url(self.url + '/')
        expect(self.page.locator('.cockpit-secondary > section')).to_have_count(3)
        expect(self.page.locator('#login-locked-notice')).to_have_count(0)
        self.page.locator('#nav a[href="#departments"]').click()
        self.page.locator('#department-directory-body [data-go="data/departments"]').click()
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('科室管理')
        self.page.locator('#actions [data-new="departments"]').click()
        expect(self.page.locator('#editor [name="name"]')).to_have_value('')

    def test_pending_office_attachment_upload_cannot_repaint_after_lock(self):
        self.page.locator('#nav a[href="#office"]').click()
        self.page.locator('#actions [data-office="new"]').click()
        self.page.locator('#office-form [name="title"]').fill('合成待归档事项')
        self.page.locator('#office-form [name="owner"]').fill('合成医务科经办人')
        self.page.locator('#office-form button[type="submit"]').click()
        expect(self.page.locator('#utility')).to_be_hidden()
        self.page.locator('.office-task summary').click()
        self.page.locator('.office-task[open] [data-office-files]').click()
        self.page.locator('#office-upload-file').set_input_files({
            'name': 'synthetic.txt', 'mimeType': 'text/plain', 'buffer': b'synthetic upload',
        })

        office_path = self.url + '/api/office'
        held_upload = []

        def hold_upload(route):
            if route.request.method == 'POST':
                held_upload.append(route)
            else:
                route.continue_()


        self.page.route(office_path, hold_upload)
        with self.page.expect_request(
            lambda request: request.url == office_path and request.method == 'POST'
        ):
            self.page.locator('#office-upload-form button[type="submit"]').click()
        expect(self.page.locator('#office-upload-status')).to_contain_text('正在归档')
        self.assertEqual(len(held_upload), 1)

        dialogs = self.deny_browser_dialogs()
        self.advance(30 * 60 + 2)
        self.expect_lock()
        self.assertEqual(self.page_errors, [])
        self.assertEqual(dialogs, [])
        try:
            held_upload[0].abort()
        except PlaywrightError:
            # The application's AbortController may already have terminated the route.
            pass
        self.page.unroute_all(behavior='ignoreErrors')

    def test_office_draft_survives_incomplete_status_and_locks_after_resume(self):
        self.page.locator('#nav a[href="#office"]').click()
        self.page.locator('#actions [data-office="new"]').click()
        draft = self.page.locator('#office-form [name="title"]')
        draft.fill('合成未保存办公草稿')
        expect(draft).to_have_value('合成未保存办公草稿')
        status_path = self.url + '/api/auth/status'

        def incomplete(route):
            route.fulfill(status=200, content_type='application/json', body='{"authenticated":false}')

        self.page.route(status_path, incomplete)
        with self.page.expect_response(status_path):
            self.page.evaluate(
                "window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))"
            )
        expect(draft).to_have_value('合成未保存办公草稿')
        self.page.unroute(status_path, incomplete)

        state_path = self.url + '/api/state?date=' + NOW.date().isoformat()
        snapshot = self.context.request.get(state_path)
        self.assertEqual(snapshot.status, 200)
        held_state = []

        def hold_state(route):
            held_state.append(route)

        self.page.route(state_path, hold_state)
        with self.page.expect_request(state_path):
            self.page.evaluate("() => { refresh().catch(() => {}); }")

        held_status = []

        def hold_status(route):
            held_status.append(route)

        self.page.route(status_path, hold_status)
        self.advance(30 * 60 + 2)
        cover = self.page.locator('#session-review')
        expect(cover).to_be_visible()
        self.assertTrue(held_status)
        self.assertEqual(len(held_state), 1)
        held_state[0].fulfill(response=snapshot)
        expect(cover).to_be_visible()

        dialogs = self.deny_browser_dialogs()
        pending = held_status.pop()
        self.page.unroute(status_path, hold_status)
        pending.continue_()
        self.expect_lock()
        self.assertEqual(dialogs, [])
        expect(self.page.get_by_text('合成未保存办公草稿')).to_have_count(0)

    def test_tabs_share_idle_deadline_without_extending_it_on_resume(self):
        with self.page.expect_response(self.url + '/api/auth/status'):
            self.advance(61)
        expect(self.page.locator('#session-review')).to_be_hidden()
        self.continue_session(lambda: self.page.keyboard.press('ArrowLeft'))
        renewed = self.session_times()

        peer = self.context.new_page()
        self.addCleanup(peer.close)
        peer.set_default_timeout(5000)
        peer.goto(self.url)
        expect(peer.locator('.cockpit-secondary > section')).to_have_count(3)
        self.assertEqual(self.session_times(), renewed)

        self.seconds += 9
        peer.clock.fast_forward(9000)
        with peer.expect_response(self.url + '/api/auth/status') as status:
            peer.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))")
        self.assertEqual(status.value.json()['session']['idle_remaining_ms'], (30 * 60 - 9) * 1000)
        self.assertEqual(self.session_times(), renewed)

    def session_cookie(self):
        return next(cookie['value'] for cookie in self.context.cookies()
                    if cookie['name'] == auth_module.COOKIE)

    def session_times(self):
        cookie = self.session_cookie()
        with self.server.lock:
            return self.server.auth.sessions[cookie]

    def deny_browser_dialogs(self):
        kinds = []

        def deny(dialog):
            kinds.append(dialog.type)
            dialog.dismiss()

        self.page.on('dialog', deny)
        return kinds
