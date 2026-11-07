"""Isolated real-browser workflow regressions; never opens production data."""
import io
import os
import sys
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from medical_admin.db import Store
from medical_admin.server import Server


class WorkflowBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        executable = os.environ.get('CHROMIUM_PATH')
        if not executable and Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome').exists():
            executable = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        cls.browser = cls.playwright.chromium.launch(executable_path=executable, headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/'medical.sqlite3')
        self.now = date.today().isoformat()
        self.old = (date.today()-timedelta(days=90)).isoformat()
        self.recent = (date.today()-timedelta(days=30)).isoformat()
        self.a = self.save('departments', dict(name='内科',category='临床',status='启用'), self.old)
        self.b = self.save('departments', dict(name='外科',category='临床',status='启用'), self.old)
        self.person = self.save('people', dict(employee_no='0001',name='测试医生',category='医生',department=self.a,
            position='无',status='在职',grade='中级',title='主治医师',phone='旧号码',completed_date=self.old), self.old)
        row = self.store.current(self.old)['people'][self.person]
        self.save('people', dict(row,department=self.b,grade='副高',title='副主任医师',phone='新号码'), self.recent,self.person)
        self.server = Server(('127.0.0.1',0),self.store)
        self.server.auth.setup('workflow-test-password')
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        def close_server():
            self.server.shutdown();self.server.server_close();self.thread.join()
        self.addCleanup(close_server)
        self.context = self.browser.new_context(viewport={'width':1440,'height':1050})
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(4000)
        self.errors = []
        self.page.on('pageerror',lambda error:self.errors.append(str(error)))
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.page.goto(self.url)
        self.page.locator('#password').fill('workflow-test-password')
        self.page.locator('#login-submit').click()
        self.page.wait_for_selector('#nav a')

    def tearDown(self):
        self.assertEqual(self.errors,[])

    def save(self,kind,data,at,id=None):
        return self.store.apply([dict(entity=kind,id=id,data=data,effective=at)])['ids'][0]

    def record(self,id=None,at=None):
        return self.store.current(at or self.now)['people'][id or self.person]

    def asof(self,at):
        self.page.locator('#asof').fill(at)
        self.page.locator('#asof').dispatch_event('change')
        expect(self.page.locator('#footer-date')).to_contain_text(at)

    def edit(self,id=None):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'#list-table [data-edit="people"][data-id="{id or self.person}"]').click()
        expect(self.page.locator('#editor')).to_be_visible()

    def field(self,key):
        return self.page.locator(f'#editor [name="{key}"]')

    def effective(self,at,keep=True):
        handler=lambda dialog:dialog.accept() if keep else dialog.dismiss()
        self.page.on('dialog',handler)
        try:
            with self.page.expect_response(lambda r:'/api/state?date='+at in r.url):
                self.field('_effective').fill(at)
        finally:
            self.page.remove_listener('dialog',handler)
        expect(self.page.locator('#editor button[type=submit]')).to_be_enabled()

    def submit(self):
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_be_visible()
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#editor')).not_to_be_visible()

    def test_settled_person_edit(self):
        self.edit();self.field('phone').fill('今天电话');self.submit()
        self.assertEqual(self.record()['phone'],'今天电话')
        self.assertEqual(self.record()['completed_date'],self.old)
        self.assertEqual(self.record(at=self.old)['phone'],'旧号码')
        self.edit();self.field('completed_date').fill(self.recent)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#form-error')).to_contain_text('生效日期')

    def test_historical_edit_baseline(self):
        self.asof(self.old);self.edit()
        expect(self.field('_effective')).to_have_value(self.now)
        expect(self.field('department')).to_have_value(self.b)
        expect(self.field('grade')).to_have_value('副高')
        self.field('phone').fill('今天电话');self.submit()
        self.assertEqual((self.record()['department'],self.record()['grade']),(self.b,'副高'))
        self.assertEqual(self.record(at=self.old)['phone'],'旧号码')

    def test_effective_date_change_keeps_only_intended_edits(self):
        self.edit();self.field('phone').fill('有意修改')
        self.effective(self.old)
        expect(self.field('department')).to_have_value(self.a)
        expect(self.field('grade')).to_have_value('中级')
        expect(self.field('phone')).to_have_value('有意修改')
        self.effective(self.now,keep=False)
        expect(self.field('phone')).to_have_value('新号码')
        expect(self.field('department')).to_have_value(self.b)
        self.page.route('**/api/state?date='+self.old,lambda route:route.fulfill(status=500,json={'error':'测试读取失败'}))
        self.field('_effective').fill(self.old)
        expect(self.page.locator('#form-error')).to_contain_text('读取失败')
        expect(self.page.locator('#editor button[type=submit]')).to_be_disabled()

    def test_editor_ignores_out_of_order_baselines(self):
        self.edit();pending=[]
        self.page.route('**/api/state?date='+self.old,lambda route:pending.append(route))
        self.field('_effective').fill(self.old)
        self.page.wait_for_timeout(100)
        self.effective(self.recent)
        self.assertTrue(pending)
        pending[0].continue_()
        self.page.wait_for_timeout(150)
        expect(self.field('_effective')).to_have_value(self.recent)
        expect(self.field('department')).to_have_value(self.b)
        self.field('phone').fill('正确日期');self.submit()
        self.assertEqual(self.record(at=self.recent)['phone'],'正确日期')
        self.assertEqual(self.record(at=self.old)['phone'],'旧号码')

    def test_editor_concurrent_update_is_not_overwritten(self):
        self.edit();self.field('phone').fill('窗口旧编辑')
        self.save('people',dict(self.record(),phone='其他窗口更新'),self.now,self.person)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#form-error')).to_contain_text('数据已变化')
        self.assertEqual(self.record()['phone'],'其他窗口更新')

    def test_explicit_history_correction_shows_full_diff(self):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-detail="people"][data-id="{self.person}"]').first.click()
        history=self.page.locator('#record-history details').last
        history.locator('summary').click()
        history.locator('[data-revert]').click()
        expect(self.page.locator('#editor')).to_be_visible()
        self.effective(self.now)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('科室')
        expect(self.page.locator('#edit-preview')).to_contain_text('中级')
        expect(self.page.locator('#edit-preview')).to_contain_text(self.old)
        before=len(self.store.history('people',self.person))
        self.page.once('dialog',lambda dialog:dialog.accept())
        self.page.locator('#editor [data-close=editor]').first.click()
        self.assertEqual(len(self.store.history('people',self.person)),before)

    def test_daily_manual_changes_keep_history(self):
        self.edit()
        self.field('department').select_option(self.a)
        self.field('grade').select_option('正高')
        self.field('title').fill('主任医师');self.field('position').fill('教学秘书')
        self.field('phone').fill('手工更新电话');self.submit()
        row=self.record()
        self.assertEqual((row['department'],row['grade'],row['position'],row['phone']),(self.a,'正高','教学秘书','手工更新电话'))
        self.assertEqual(self.record(at=self.recent)['grade'],'副高')
        self.page.evaluate("location.hash='contacts'")
        expect(self.page.locator('#list-table')).to_contain_text('手工更新电话')
        self.asof(self.old)
        expect(self.page.locator('#list-table')).to_contain_text('旧号码')


if __name__=='__main__':
    unittest.main()
