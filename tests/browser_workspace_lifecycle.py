"""Navigation, termination and recovery with disposable local browser fixtures."""
import unittest

from playwright.sync_api import expect

import browser_workflow
from medical_admin.office import Office


class WorkspaceLifecycle(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save

    def setUp(self):
        browser_workflow.WorkflowBrowser.setUp(self)
        self.prompts = []
        self.accept = False
        self.shutdown = []
        self.page.on('dialog', self.handle)
        self.page.route('**/api/shutdown', self.stop)

    def stop(self, route):
        self.shutdown.append(route.request.method)
        route.fulfill(json={'ok': True})

    def handle(self, dialog):
        self.prompts.append(dialog.message)
        if self.accept:
            dialog.accept()
        else:
            dialog.dismiss()

    def account(self, key):
        self.page.locator('.account-menu summary').click()
        self.page.locator('#' + key).click()

    def test_discarding_quality_draft_is_explicit_and_never_claims_saved(self):
        p = self.page
        p.locator('#nav a[href="#quality"]').click()
        p.get_by_role('button', name='直接抽检', exact=True).first.click()
        draft = p.get_by_label('名单来源', exact=True)
        draft.fill('未保存的合成来源')
        self.account('shutdown')
        self.assertIn('未保存', self.prompts[-1])
        self.assertEqual(self.shutdown, [])
        expect(draft).to_have_value('未保存的合成来源')
        self.accept = True
        self.account('shutdown')
        expect(p.locator('h1')).to_have_text('程序已退出')
        self.assertEqual(self.shutdown, ['POST'])
        self.assertEqual(len(self.prompts), 2)
        expect(p.locator('body')).not_to_contain_text('数据已保存')
        self.assertFalse(p.evaluate("()=>dispatchEvent(new Event('beforeunload',{cancelable:true}))===false"))

    def test_clean_exit_single_confirmation_and_failed_exit_stays_usable(self):
        self.accept = True
        self.page.route('**/api/shutdown', lambda r: r.fulfill(status=503, json={'error': '合成失败'}), times=1)
        self.account('shutdown')
        expect(self.page.locator('#toast')).to_have_text('合成失败')
        self.assertNotIn('未保存', self.prompts[0])
        self.account('shutdown')
        expect(self.page.locator('h1')).to_have_text('程序已退出')
        self.assertEqual(self.shutdown, ['POST'])
        self.assertEqual(len(self.prompts), 2)

    def office_draft(self):
        office = Office(self.store)
        office.change(dict(action='save', revision=office.read()['revision'],
                           item=dict(kind='tasks', title='合成事项', priority='中', status='待处理', date=self.now)))
        p = self.page
        to_office = p.locator('#nav a[href="#office"]')
        to_office.click()
        summary = p.locator('.office-task-detail > summary').first
        summary.click()
        draft = p.locator('.office-task textarea').first
        draft.fill('合成办公草稿')
        summary.click()
        return to_office, summary, draft

    def test_office_draft_survives_visits_and_cancelled_exit(self):
        p = self.page
        to_office, summary, draft = self.office_draft()
        p.locator('#nav a[href="#dashboard"]').click()
        expect(p.locator('#quality-home')).to_be_visible()
        self.assertEqual(self.prompts, [])
        self.account('shutdown')
        self.assertIn('未保存', self.prompts[-1])
        self.account('logout')
        self.assertIn('未保存', self.prompts[-1])
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(self.shutdown, [])
        to_office.click()
        summary.click()
        expect(draft).to_have_value('合成办公草稿')
        self.accept = True
        self.account('logout')
        expect(p.locator('#password')).to_be_visible()
        self.assertEqual(len(self.prompts), 3)

    def test_failed_restore_keeps_drafts_and_success_reloads_once(self):
        p = self.page
        backup = self.store.backup(self.server.backups)
        previous = self.store.history()
        to_office, summary, draft = self.office_draft()

        def restore(contents):
            p.evaluate("location.hash='data/backups'")
            p.locator('[data-action=restore]').click()
            p.locator('#restore-file').set_input_files(dict(name='合成.sqlite3',
                mimeType='application/octet-stream', buffer=contents))
            with p.expect_response('**/api/restore') as upload:
                p.locator('#restore-confirm').click()
            return upload.value.status

        self.accept = True
        self.assertEqual(restore(b'invalid synthetic input'), 400)
        expect(p.locator('#restore-confirm')).to_be_enabled()
        self.assertIn('未保存', self.prompts[0])
        self.assertTrue(Office(self.store).read()['items'])
        p.keyboard.press('Escape')
        to_office.click()
        summary.click()
        expect(draft).to_have_value('合成办公草稿')
        self.prompts.clear()
        with p.expect_navigation(wait_until='domcontentloaded'):
            self.assertEqual(restore(backup.read_bytes()), 200)
        expect(p.locator('#backup-list')).to_be_visible()
        self.assertEqual(len(self.prompts), 1)
        self.assertIn('未保存', self.prompts[0])
        self.assertFalse(Office(self.store).read()['items'])
        self.assertEqual(self.store.history(), previous)
        self.account('logout')
        expect(p.locator('#password')).to_be_visible()
        self.assertEqual(len(self.prompts), 1)

    def test_pending_quality_request_blocks_exit_without_dropping_work(self):
        p = self.page
        held = []
        p.route('**/api/quality', lambda r: held.append(r), times=1)
        with p.expect_request('**/api/quality'):
            p.locator('#nav a[href="#quality"]').click()
        try:
            expect(p.locator('#quality-workspace')).to_have_attribute('aria-busy', 'true')
            self.account('shutdown')
            expect(p.locator('#toast')).to_contain_text('正在处理')
            self.assertEqual((self.shutdown, self.prompts), ([], []))
        finally:
            held[0].continue_()
        expect(p.locator('.mq-metric').first).to_be_visible()
        self.account('shutdown')
        self.assertEqual(len(self.prompts), 1)
        self.assertNotIn('未保存', self.prompts[0])

    def test_setting_change_guards_navigation_until_reverted(self):
        p = self.page
        p.evaluate("location.hash='data/settings'")
        directory = p.locator('#external-form [name=directory]')
        original = directory.input_value()
        directory.fill('合成路径，仅输入')
        self.account('logout')
        self.assertTrue(self.prompts and '未保存' in self.prompts[-1])
        p.locator('#nav a[href="#dashboard"]').click()
        expect(directory).to_have_value('合成路径，仅输入')
        self.assertTrue(p.url.endswith('#data/settings'))
        self.assertEqual(len(self.prompts), 2)
        directory.fill(original)
        p.locator('#nav a[href="#dashboard"]').click()
        expect(p.locator('#quality-home')).to_be_visible()
        self.account('logout')
        expect(p.locator('#password')).to_be_visible()
        self.assertEqual(len(self.prompts), 2)

    def test_backup_stays_pending_across_pages_and_cannot_be_submitted_twice(self):
        p, held = self.page, []
        p.route('**/api/backup', lambda route: held.append(route))
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('#office-calendar')).to_be_visible()
        p.evaluate("location.hash='data/backups'")
        with p.expect_request('**/api/backup'):
            p.locator('[data-action=backup]').click()
        try:
            p.locator('#nav a[href="#office"]').click()
            expect(p.locator('#office-calendar')).to_be_visible()
            p.evaluate("location.hash='data/backups'")
            p.locator('[data-action=backup]').click()
            self.account('shutdown')
            self.assertEqual(len(held), 1)
            self.assertEqual((self.prompts, self.shutdown), ([], []))
        finally:
            for route in held:
                route.fulfill(status=503, json={'error': '合成备份失败'})
        expect(p.locator('#toast')).to_have_text('合成备份失败')
        self.account('shutdown')
        self.assertEqual(len(self.prompts), 1)
        self.assertNotIn('未保存', self.prompts[0])

    def test_slow_exit_protects_edits_and_restores_the_page_on_failure(self):
        p, held = self.page, []
        self.accept = True
        p.route('**/api/shutdown', lambda route: held.append(route), times=1)
        with p.expect_request('**/api/shutdown'):
            self.account('shutdown')
        try:
            self.assertTrue(p.locator('body').evaluate('body => body.inert'))
            p.locator('#shutdown').dispatch_event('click')
            self.assertEqual((len(self.prompts), self.shutdown), (1, []))
        finally:
            held[0].fulfill(status=503, json={'error': '合成拒绝退出'})
        expect(p.locator('#toast')).to_have_text('合成拒绝退出')
        self.assertFalse(p.locator('body').evaluate('body => body.inert'))
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('#office-calendar')).to_be_visible()

    def test_late_import_failure_does_not_replace_the_new_workspace(self):
        p, held = self.page, []
        p.route('**/quality.js', lambda route: held.append(route), times=1)
        with p.expect_request('**/quality.js'):
            p.locator('#nav a[href="#quality"]').click()
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('#office-calendar')).to_be_visible()
        with p.expect_event('requestfailed', lambda request: request.url.endswith('/quality.js')):
            held[0].abort('failed')
        p.evaluate('new Promise(done => requestAnimationFrame(done))')
        expect(p.locator('#office-calendar')).to_be_visible()
        expect(p.locator('[data-retry-workspace]')).to_have_count(0)

    def test_office_primary_action_next_to_heading(self):
        p = self.page
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('#office-calendar')).to_be_visible()
        for width in (1920, 1440, 1280, 1024, 720):
            with self.subTest(width=width):
                p.set_viewport_size({'width': width, 'height': 525 if width == 720 else 1050})
                title = p.locator('#page-title').bounding_box()
                expect(p.locator('[data-office=backup]')).to_have_count(0)
                button = p.locator('#actions [data-office=new]').bounding_box()
                self.assertLess(button['y'], title['y'] + title['height'])
                self.assertTrue(p.locator('#actions').evaluate(
                    'el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1'))
                self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))

    def test_backup_scope_in_data_and_restore_only(self):
        p = self.page
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('#office-calendar')).to_be_visible()
        expect(p.locator('#office-backup-scope')).to_have_count(0)
        p.evaluate("location.hash = 'data/backups'")
        expect(p.locator('#content')).to_contain_text('病历质控')
        p.locator('[data-action="restore"]').click()
        expect(p.locator('#utility-content')).to_contain_text('病历质控')
        p.locator('#restore-file').set_input_files(dict(name='合成.sqlite3', mimeType='application/octet-stream',
                                                      buffer=b'synthetic'))
        p.locator('#restore-confirm').click()
        for name in ('培训', '会诊', '医疗技术与授权', '病历质控', '附件', '登录密码不变'):
            self.assertIn(name, self.prompts[-1])
