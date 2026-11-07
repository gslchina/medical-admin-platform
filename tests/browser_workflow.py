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
        self.page.route('**/api/state?date='+self.old,lambda route:pending.append(route),times=1)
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

    def department(self,id=None):
        self.page.evaluate("location.hash='departments'")
        self.page.locator(f'#list-table [data-detail=departments][data-id="{id or self.b}"]').first.click()
        expect(self.page.locator('#detail')).to_be_visible()

    def seed_members(self):
        for number,grade in [('0002','中级'),('0003','')]:
            self.save('people',dict(employee_no=number,name='人员'+number,category='医生',department=self.b,
                position='无',status='在职',grade=grade),self.old)
        self.save('activities',dict(person=self.person,kind='进修',start=self.old,end=self.now,
            destination='院外进修',off_duty='脱岗',status='有效'),self.old)

    def seed_beds(self):
        self.w1=self.save('wards',dict(name='一病区',building='1号楼',floor='3层',status='启用',count_mode='床位明细'),self.old)
        self.w2=self.save('wards',dict(name='二病区',building='2号楼',floor='5层',status='启用',count_mode='数量台账'),self.old)
        self.save('allocations',dict(ward=self.w2,department=self.b,count=5),self.old)
        self.beds=[]
        for ward,numbers in [(self.w1,['101','102']),(self.w2,['201','202'])]:
            for number in numbers:
                self.beds.append(self.save('beds',dict(number=number,ward=ward,department=self.b,room='房间'+number),self.old))

    def test_department_members_and_grades(self):
        self.seed_members();self.page.reload();self.department()
        expect(self.page.locator('[data-member-scope=all]')).to_contain_text('3')
        expect(self.page.locator('[data-member-scope=off_duty]')).to_contain_text('1')
        expect(self.page.locator('[data-member-scope=on_duty]')).to_contain_text('2')
        expect(self.page.locator('#department-grades')).to_contain_text('待补充')
        self.page.locator('[data-member-scope=on_duty]').click()
        expect(self.page.locator('#department-members .member-record')).to_have_count(2)
        expect(self.page.locator('#department-members')).not_to_contain_text('测试医生')
        expect(self.page.locator('#department-grades [data-grade="副高"]')).to_contain_text('0')
        self.page.locator('[data-member-scope=off_duty]').click()
        expect(self.page.locator('#department-members .member-record')).to_have_count(1)
        expect(self.page.locator('#department-members')).to_contain_text('测试医生')

    def test_department_beds_grouped_and_incomplete(self):
        self.seed_beds();self.page.reload();self.department()
        expect(self.page.locator('[data-department-jump=beds]')).to_contain_text('7 张')
        self.page.locator('[data-department-jump=beds]').click()
        expect(self.page.locator('#department-beds')).to_be_in_viewport()
        expect(self.page.locator('#department-beds')).to_contain_text('开放床位 · 7 张')
        w1=self.page.locator(f'[data-bed-ward="{self.w1}"]')
        w2=self.page.locator(f'[data-bed-ward="{self.w2}"]')
        expect(w1).to_contain_text('101');expect(w1).not_to_contain_text('201')
        expect(w2).to_contain_text('201');expect(w2).not_to_contain_text('101')
        expect(w2).to_contain_text('待补齐 3 张')
        expect(w2).to_contain_text('2号楼')

    def test_department_empty_history_and_bed_navigation(self):
        self.seed_beds();self.page.reload();self.department(self.a)
        expect(self.page.locator('[data-member-scope=all]')).to_contain_text('0')
        expect(self.page.locator('#department-beds')).to_contain_text('0 张')
        self.page.locator('#detail [data-close]').click();self.department()
        self.page.locator(f'[data-bed-ward="{self.w2}"] [data-bed-maintain]').click()
        expect(self.page.locator('#detail')).not_to_be_visible()
        expect(self.page.locator('#list-table')).to_contain_text('5')
        expect(self.page.locator('#list-table')).to_contain_text('二病区')
        self.save('beds',dict(self.store.current(self.now)['beds'][self.beds[0]],department=self.a),self.now,self.beds[0])
        self.asof(self.old);self.department()
        expect(self.page.locator('#department-beds')).to_contain_text('7 张')


    def seed_contacts(self):
        self.contact=self.save('contacts',dict(name='总值班',kind='公用',group='医务科',phone='固定电话-100',
            extra='夜间应急：短号800',status='启用'),self.old)
        self.linked=self.save('contacts',dict(name='医生关联项',kind='个人',person=self.person,status='启用',extra='专线用途'),self.old)

    def test_bulk_transfer_rebases_at_effective_date(self):
        self.asof(self.old)
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-select="{self.person}"]').check()
        self.page.locator('[data-action=bulk]').click()
        self.page.locator('#bulk-dept').select_option(self.a)
        self.page.locator('#bulk-date').fill(self.now)
        self.page.once('dialog',lambda dialog:dialog.accept())
        self.page.locator('#bulk-save').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.assertEqual(self.record()['department'],self.a)
        self.assertEqual(self.record()['grade'],'副高')
        self.assertEqual(self.record()['phone'],'新号码')

    def test_bulk_transfer_keeps_captured_date_during_delayed_read(self):
        self.asof(self.old)
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-select="{self.person}"]').check()
        self.page.locator('[data-action=bulk]').click()
        self.page.locator('#bulk-dept').select_option(self.a)
        self.page.locator('#bulk-date').fill(self.old)
        pending=[]
        self.page.route('**/api/state?date='+self.old,lambda route:pending.append(route),times=1)
        self.page.locator('#bulk-save').click()
        self.page.wait_for_timeout(100)
        self.assertEqual(len(pending),1)
        self.page.locator('#bulk-date').fill(self.now)
        dialogs=[]
        def accept(dialog):
            dialogs.append(dialog.message);dialog.accept()
        self.page.once('dialog',accept)
        pending[0].continue_()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.assertIn(self.old,dialogs[0])
        self.assertEqual(self.record()['grade'],'副高')
        self.assertEqual(self.record()['phone'],'新号码')
        self.assertEqual(self.record()['department'],self.b)

    def test_query_change_history_export_journey(self):
        from openpyxl import load_workbook
        self.seed_members();self.seed_beds();self.seed_contacts();self.page.reload()
        self.search('外科').locator(f'[data-detail=departments][data-id="{self.b}"]').click()
        expect(self.page.locator('[data-member-scope=all]')).to_contain_text('3')
        expect(self.page.locator('#department-beds')).to_contain_text('7 张')
        self.page.locator('#detail [data-close]').click()
        self.edit();self.field('department').select_option(self.a);self.field('phone').fill('手工电话');self.submit()
        self.page.evaluate("location.hash='beds'")
        self.page.locator(f'[data-select="{self.beds[0]}"]').check()
        self.page.locator('[data-action=bulk]').click();self.page.locator('#bulk-dept').select_option(self.a)
        self.page.locator('#bulk-date').fill(self.now)
        self.page.once('dialog',lambda d:d.accept());self.page.locator('#bulk-save').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.department(self.a)
        expect(self.page.locator('[data-member-scope=off_duty]')).to_contain_text('1')
        self.page.locator('#detail').get_by_role('button',name='测试医生',exact=True).first.click()
        self.page.locator('#detail [data-return]').first.click();self.submit()
        self.page.locator('#detail [data-close]').click();self.department(self.a)
        expect(self.page.locator('[data-member-scope=on_duty]')).to_contain_text('1')
        expect(self.page.locator('#department-beds')).to_contain_text('1 张')
        self.page.locator('#detail [data-close]').click()
        self.page.evaluate("location.hash='data/people'")
        self.page.locator('[data-new=people]').first.click()
        for key,value in dict(employee_no='0004',name='手工新增',position='无').items():self.field(key).fill(value)
        self.field('department').select_option(self.a);self.submit()
        self.assertEqual(len(self.store.current(self.now)['people']),4)
        self.asof(self.recent)
        self.page.locator('#filter').select_option(self.b)
        with self.page.expect_download() as dl:self.page.locator('[data-action=export]').click()
        file=Path(self.temp.name)/'history.xlsx';dl.value.save_as(file)
        wb=load_workbook(file);self.assertEqual(wb.active.max_row,4);wb.close()
        self.department(self.b)
        expect(self.page.locator('#department-beds')).to_contain_text('7 张')
        self.assertEqual(self.record(at=self.recent)['phone'],'新号码')

    def test_layout_screenshots(self):
        self.seed_members();self.seed_beds();self.seed_contacts();self.page.reload();self.department()
        output=Path(os.environ.get('WORKFLOW_SCREENSHOTS','/private/tmp/medical-workflow-screenshots'))
        output.mkdir(parents=True,exist_ok=True)
        for width,height in [(1366,768),(1440,1050),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertTrue(self.page.locator('#detail').evaluate('(d)=>d.scrollWidth<=d.clientWidth'))
            self.page.screenshot(path=str(output/f'department-{width}.png'))
            self.page.locator('#department-beds').scroll_into_view_if_needed()
            self.page.screenshot(path=str(output/f'beds-{width}.png'))
            self.page.locator('.department-header').scroll_into_view_if_needed()
        self.page.locator('#detail [data-close]').click();self.edit();self.field('phone').fill('核对电话号码')
        self.page.locator('#editor button[type=submit]').click();expect(self.page.locator('#edit-preview')).to_be_visible()
        for width,height in [(1366,768),(1440,1050),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.locator('#editor').evaluate('(d)=>d.scrollWidth<=d.clientWidth'))
            self.page.locator('#edit-preview').scroll_into_view_if_needed()
            self.page.screenshot(path=str(output/f'editor-{width}.png'))
        self.page.once('dialog',lambda d:d.accept());self.page.locator('#editor [data-close=editor]').first.click()
        self.search('夜间')
        for width,height in [(1366,768),(1440,1050),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.page.screenshot(path=str(output/f'search-{width}.png'),full_page=True)

    def search(self,text):
        self.page.evaluate("location.hash='dashboard'")
        self.page.locator('#global-search').fill(text)
        return self.page.locator('#global-results')

    def test_search_functional_department_and_phone_purpose(self):
        self.seed_contacts();self.page.reload()
        for text in ['医务科','总值班','夜间']:
            results=self.search(text)
            expect(results).to_contain_text('固定电话-100')
            expect(results).to_contain_text('夜间应急')
        self.page.evaluate("location.hash='contacts'")
        self.page.locator('#search').fill('医务科')
        expect(self.page.locator('#list-table')).to_contain_text('固定电话-100')
        expect(self.page.locator('#list-table')).to_contain_text('夜间应急')

    def test_search_linked_phone_uses_view_date(self):
        self.seed_contacts();self.page.reload()
        result=self.search('测试医生')
        expect(result.locator(f'[data-detail=people][data-id="{self.person}"]')).to_have_count(1)
        expect(result).to_contain_text('新号码')
        self.asof(self.old)
        self.page.locator('#global-search').fill('0001')
        expect(self.page.locator('#global-results')).to_contain_text('旧号码')
        expect(self.page.locator('#global-results')).not_to_contain_text('新号码')

    def test_filtered_export_matches_visible_people_and_contacts(self):
        from openpyxl import load_workbook
        self.seed_members();self.seed_contacts();self.page.reload()
        self.page.evaluate("location.hash='data/people'")
        self.page.locator('#filter').select_option(self.b)
        self.page.locator('#grade-filter').select_option('中级')
        expect(self.page.locator('#row-count')).to_have_text('1 条记录')
        with self.page.expect_download() as dl:self.page.locator('[data-action=export]').click()
        file=Path(self.temp.name)/'people.xlsx';dl.value.save_as(file)
        wb=load_workbook(file);self.assertEqual(wb.active.max_row,2)
        self.assertEqual(wb.active['A2'].value,'0002');wb.close()
        self.page.evaluate("location.hash='contacts'")
        self.page.locator('#filter').select_option('医务科');self.page.locator('#search').fill('夜间')
        expect(self.page.locator('#row-count')).to_have_text('1 条记录')
        with self.page.expect_download() as dl:self.page.locator('[data-action=export]').click()
        file=Path(self.temp.name)/'contacts.xlsx';dl.value.save_as(file)
        wb=load_workbook(file);self.assertEqual(wb.active.max_row,2)
        self.assertEqual(wb.active['A2'].value,'总值班')
        self.assertEqual(wb['填写说明']['B1'].value,self.now);wb.close()


if __name__=='__main__':
    unittest.main()
