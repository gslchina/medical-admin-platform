"""Real Excel dialog, synthetic records, local HTTP only."""
import io
import unittest

from openpyxl import Workbook
from playwright.sync_api import expect

import browser_workflow


class ExcelImportBrowser(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    record = browser_workflow.WorkflowBrowser.record
    seed_beds = browser_workflow.WorkflowBrowser.seed_beds
    public = ['电话名称／个人姓名', '类型', '短号', '状态']
    linked = ['电话名称／个人姓名', '类型', '关联人员', '短号', '状态', '备注']

    def setUp(self):
        browser_workflow.WorkflowBrowser.setUp(self)
        self.page.evaluate("location.hash='data/exchange'")
        self.dialog = self.page.locator('#utility')
        self.result = self.page.locator('#import-result')
        self.commit = self.page.locator('#import-commit')
        self.check = self.page.locator('#import-preview')

    def open(self, entity='contacts'):
        self.page.locator(f'[data-import="{entity}"]').click()
        expect(self.dialog).to_be_visible()
        self.assertFalse(self.commit.count())

    def choose(self, headers, *rows, title='院内电话', filename='同名资料.xlsx'):
        book = Workbook()
        book.active.title = title
        book.active.append(headers)
        for row in rows:
            book.active.append(row)
        if headers == self.public:
            other = book.create_sheet('乙表')
            other.append(headers)
            other.append(['模拟乙表', '公用', '0014', '启用'])
        stream = io.BytesIO()
        book.save(stream)
        book.close()
        self.page.locator('#import-file').set_input_files(dict(
            name=filename, mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            buffer=stream.getvalue()))

    def preview(self, status=200):
        with self.page.expect_response('**/api/import/preview') as response:
            self.check.click()
        self.assertEqual(response.value.status, status)
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')

    def ready(self):
        self.open()
        self.choose(self.public, ['模拟甲', '公用', '0012', '启用'])
        self.preview()
        expect(self.commit).to_be_enabled()

    def test_all_nine_imports_invalidate_same_name_replacements(self):
        self.seed_beds()
        self.save('people', dict(employee_no='0099', name='轮转医生', category='医生',
                                 department='__unassigned__', status='在职'), self.old)
        cases = {
            'buildings': (['楼幢名称', '地上楼层数', '状态'], ['模拟楼', 4, '启用']),
            'departments': (['科室名称', '类别', '状态'], ['模拟科', '临床', '启用']),
            'people': (['工号', '姓名', '人员类别', '所属科室', '在职状态'], ['0002', '模拟乙', '医生', '内科', '在职']),
            'wards': (['病区名称', '楼幢', '楼层', '统计依据', '状态'], ['模拟病区', '1号楼', '2层', '床位明细', '启用']),
            'beds': (['床号', '病区', '所属科室'], ['0008', '一病区', '外科']),
            'allocations': (['病区', '科室', '开放床位数'], ['二病区', '外科', 7]),
            'rotations': (['人员', '轮转科室', '开始日期', '结束日期', '状态'],
                          ['0099', '外科', self.now, self.now, '有效']),
            'contacts': (self.public, ['模拟甲', '公用', '0012', '启用']),
            'activities': (['人员', '类型', '开始日期', '预计结束日期', '事项及去向', '是否脱岗', '记录状态'],
                           ['0001', '外派', self.now, self.now, '模拟支援', '脱岗', '有效']),
        }
        snapshot = self.store.current(self.now)
        for entity, (headers, values) in cases.items():
            with self.subTest(entity=entity):
                self.open(entity)
                try:
                    note = '备注／调整原因' if entity == 'rotations' else '备注'
                    self.choose(headers + [note], values + ['甲'])
                    self.preview()
                    expect(self.commit).to_be_enabled()
                    self.choose(headers + [note], values + ['乙'])
                    self.assertFalse(self.commit.count())
                finally:
                    self.page.once('dialog', lambda d: d.accept())
                    self.dialog.locator('[data-close]').click()
                    expect(self.dialog).not_to_be_visible()
        self.assertEqual(snapshot, self.store.current(self.now))

    def test_sheet_date_and_failed_preview_discard_old_confirmation(self):
        self.ready()
        sheet = self.page.locator('#import-sheet')
        sheet.fill('乙表')
        self.assertFalse(self.commit.count())
        self.preview()
        self.assertIn('模拟乙表', self.result.inner_text())
        self.page.locator('#import-date').fill(self.recent)
        self.assertFalse(self.commit.count())
        self.preview()
        self.assertIn(self.recent, self.result.inner_text())
        sheet.fill('不存在')
        self.preview(400)
        self.assertFalse(self.commit.count())
        self.assertNotIn('模拟乙表', self.result.inner_text())
        self.assertTrue(self.result.inner_text().strip())
        self.assertFalse(self.store.current(self.now)['contacts'])

    def test_late_preview_cannot_replace_newer_result_or_write_old_file(self):
        self.open()
        self.choose(self.public, ['模拟甲', '公用', '0012', '启用'])
        pending = []
        self.page.route('**/api/import/preview', lambda route: pending.append(route), times=1)
        with self.page.expect_request('**/api/import/preview'):
            self.check.click()
        self.choose(self.public, ['模拟乙', '公用', '0013', '启用'])
        self.check.click()
        expect(self.result).to_contain_text('模拟乙')
        pending[0].continue_()
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')
        self.assertNotIn('模拟甲', self.result.inner_text())
        self.commit.click()
        expect(self.dialog).not_to_be_visible()
        saved, = self.store.current(self.now)['contacts'].values()
        self.assertEqual((saved['name'], saved['short_phone']), ('模拟乙', '0013'))

    def test_rechecking_same_inputs_revokes_confirm_even_if_request_fails(self):
        self.ready()
        visible = []

        def fail_preview(route):
            visible.append(self.commit.count())
            route.fulfill(status=400, json={'error': '模拟校验失败'})

        self.page.route('**/api/import/preview', fail_preview)
        self.preview(400)
        self.assertEqual(visible, [0])
        self.assertFalse(self.commit.count())
        self.assertIn('模拟校验失败', self.result.inner_text())

    def test_confirm_checks_current_inputs_even_without_change_event(self):
        self.ready()
        self.page.locator('#import-sheet').evaluate("el => el.value='乙表'")
        self.commit.click()
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')
        self.assertFalse(self.store.current(self.now)['contacts'])
        self.assertFalse(self.commit.count())

    def test_double_confirm_sends_one_request_and_freezes_inputs(self):
        self.ready()
        sent = []
        self.page.on('request', lambda r: sent.append(r) if r.url.endswith('/api/save') else None)
        disabled = self.commit.evaluate("""button => {
            button.click();
            button.click();
            return ['file','sheet','date','preview'].every(k => document.querySelector('#import-'+k).disabled);
        }""")
        expect(self.dialog).not_to_be_visible()
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')
        self.assertEqual(len(sent), 1)
        self.assertTrue(disabled)
        self.assertEqual(len(self.store.current(self.now)['contacts']), 1)

    def test_revision_conflict_keeps_other_edit_and_requires_fresh_preview(self):
        self.ready()
        self.save('departments', dict(name='另一个窗口', category='临床', status='启用'), self.now)
        self.page.evaluate('() => refresh()')
        with self.page.expect_response('**/api/save') as response:
            self.commit.click()
        self.assertEqual(response.value.status, 409)
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')
        self.assertFalse(self.commit.count())
        self.assertIn('刷新', self.result.inner_text())
        self.assertFalse(self.store.current(self.now)['contacts'])

    def test_lost_acknowledgement_does_not_offer_to_resend(self):
        self.ready()

        def lose_reply(route):
            response = route.fetch()
            route.fulfill(response=response, body='{')

        self.page.route('**/api/save', lose_reply)
        with self.page.expect_response('**/api/save'):
            self.commit.click()
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')
        self.assertEqual(len(self.store.current(self.now)['contacts']), 1)
        self.assertFalse(self.commit.count())
        self.assertIn('核对', self.result.inner_text())
        self.preview()
        self.assertFalse(self.commit.count())

    def test_missing_preview_revision_cannot_bypass_conflict_checks(self):
        self.ready()

        def omit_revision(route):
            response = route.fetch()
            data = response.json()
            del data['revision']
            route.fulfill(response=response, json=data)

        self.page.route('**/api/import/preview', omit_revision)
        self.preview()
        self.assertFalse(self.commit.count())
        self.assertIn('重新预检', self.result.inner_text())

    def test_empty_success_reply_requires_verification_before_retry(self):
        self.ready()

        def empty_reply(route):
            route.fulfill(response=route.fetch(), json={})

        self.page.route('**/api/save', empty_reply)
        with self.page.expect_response('**/api/save'):
            self.commit.click()
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')
        self.assertEqual(len(self.store.current(self.now)['contacts']), 1)
        self.assertTrue(self.dialog.is_visible())
        self.assertIn('核对', self.result.inner_text())
        self.assertFalse(self.commit.count())

    def test_refresh_error_after_success_does_not_report_failed_save(self):
        self.ready()
        self.page.route('**/api/state?*', lambda r: r.fulfill(status=500, json={'error': '模拟读取失败'}))
        with self.page.expect_response(lambda r: '/api/state?' in r.url):
            self.commit.click()
        expect(self.page.locator('#toast')).to_contain_text('刷新')
        self.assertIn('已导入', self.page.locator('#toast').inner_text())
        self.assertEqual(len(self.store.current(self.now)['contacts']), 1)

    def test_linked_phone_is_shown_before_keyboard_commit(self):
        self.save('people', dict(self.record(), short_phone='0071'), self.recent, self.person)
        cid = self.save('contacts', dict(name='测试医生', kind='个人', person=self.person, status='启用'), self.recent)
        self.open()
        self.choose(self.linked, ['测试医生', '个人', '0001', '0072', '启用'])
        self.check.focus()
        self.page.keyboard.press('Enter')
        expect(self.commit).to_be_enabled()
        shown = self.result.inner_text()
        self.assertNotIn('无变化', shown)
        for text in ('同名资料.xlsx', '院内电话', self.now, '人员档案', '0001', '分机', '0071', '0072'):
            self.assertIn(text, shown)
        self.assertEqual(self.record()['short_phone'], '0071')
        self.commit.focus()
        self.page.keyboard.press('Enter')
        expect(self.dialog).not_to_be_visible()
        self.assertEqual(self.record()['short_phone'], '0072')
        self.assertEqual(self.record(at=self.recent)['short_phone'], '0071')
        self.assertEqual(self.store.current(self.now)['contacts'][cid]['short_phone'], '')

    def test_mixed_row_separates_contact_and_profile_and_preserves_literal_text(self):
        self.save('people', dict(self.record(), short_phone='0071'), self.recent, self.person)
        cid = self.save('contacts', dict(name='测试医生', kind='个人', person=self.person,
                                         notes='原备注', status='启用'), self.recent)
        self.open()
        self.choose(self.linked, ['测试医生', '个人', '0001', '0072', '启用', '<i>新备注</i>'])
        self.preview()
        shown = self.result.inner_text()
        for text in ('识别 1 行', '待保存 2 条', '联系人 1 条', '人员档案 1 条', '原备注', '<i>新备注</i>', '0071', '0072'):
            self.assertIn(text, shown)
        self.assertEqual(self.result.locator('i').count(), 0)
        self.commit.click()
        expect(self.dialog).not_to_be_visible()
        self.assertEqual(self.record()['short_phone'], '0072')
        self.assertEqual(self.store.current(self.now)['contacts'][cid]['notes'], '<i>新备注</i>')

    def test_duplicate_new_contact_blocks_batch_until_numbers_share_one_row(self):
        headers = self.linked + ['手机号／固定电话']
        public = ['值班室', '公用', None, '0055', '启用']
        combined = ['测试医生', '个人', '0001', '0072', '启用', '白班', '0012']
        before = self.store.current(self.now)
        self.open()
        self.choose(headers, ['测试医生', '个人', '0001', None, '启用', '白班', '0012'],
                    public, ['测试医生', '个人', '0001', '0072', '启用'])
        self.preview()
        self.assertFalse(self.commit.count())
        for text in ('2、4', '0001', '重复', '一行'):
            self.assertIn(text, self.result.inner_text())
        self.assertEqual(self.store.current(self.now), before)

        self.choose(headers, combined, public)
        self.preview()
        self.commit.click()
        expect(self.dialog).not_to_be_visible()
        contacts = self.store.current(self.now)['contacts']
        self.assertEqual(len(contacts), 2)
        linked, = [row for row in contacts.values() if row['person'] == self.person]
        self.assertEqual(linked['notes'], '白班')
        self.assertEqual((self.record()['phone'], self.record()['short_phone']), ('0012', '0072'))
        self.open()
        self.choose(headers, combined, public)
        self.preview()
        self.assertIn('待保存 0 条', self.result.inner_text())
        self.assertFalse(self.commit.count())

    def test_new_contact_before_scheduled_link_requires_date_review(self):
        self.save('contacts', dict(name='测试医生', kind='个人', person=self.person,
                                   notes='原安排', status='启用'), self.now)
        scheduled = self.store.current(self.now)['contacts']
        earlier = self.store.current(self.recent)
        self.open()
        date = self.page.locator('#import-date')
        date.fill(self.recent)
        self.choose(self.linked, ['测试医生', '个人', '0001', '0072', '启用'])
        self.preview()
        self.assertFalse(self.commit.count())
        for text in ('第 2 行', '0001', self.now, '生效'):
            self.assertIn(text, self.result.inner_text())
        self.assertEqual(self.store.current(self.recent), earlier)
        self.assertEqual(self.store.current(self.now)['contacts'], scheduled)

        date.fill(self.now)
        self.preview()
        self.assertIn('联系人 0 条，人员档案 1 条', self.result.inner_text())
        self.commit.click()
        expect(self.dialog).not_to_be_visible()
        self.assertEqual(self.store.current(self.now)['contacts'], scheduled)
        self.assertEqual(self.store.current(self.recent), earlier)
        self.assertEqual(self.record()['short_phone'], '0072')

    def test_conflicting_numbers_block_unrelated_valid_row_and_show_source_lines(self):
        self.save('contacts', dict(name='测试医生', kind='个人', person=self.person, status='启用'), self.old)
        self.open()
        self.choose(self.linked, ['测试医生', '个人', '0001', '0072', '启用'],
                    ['公用电话', '公用', None, '0002', '启用'],
                    ['测试医生', '个人', '0001', '0073', '启用'])
        self.preview()
        self.assertFalse(self.commit.count())
        shown = self.result.inner_text()
        self.assertIn('2、4', shown)
        self.assertIn('0001', shown)
        for source, value in [(2, '0072'), (4, '0073')]:
            row = self.result.locator('.checklist .contact-line').filter(has_text=f'第 {source} 行')
            self.assertIn(value, row.inner_text())
        self.assertEqual(len(self.store.current(self.now)['contacts']), 1)

    def test_filename_sheet_and_changes_render_as_text(self):
        self.open()
        self.choose(self.public, ['<b>测试名称</b>', '公用', '0023', '启用'],
                    title='<i>表名', filename='<u>表格.xlsx')
        self.preview()
        for label in ('<b>测试名称</b>', '<i>表名', '<u>表格.xlsx'):
            self.assertIn(label, self.result.inner_text())
        self.assertEqual(self.result.locator('b, i, u').count(), 0)

    def test_changing_date_while_reading_does_not_send_a_mixed_request(self):
        self.open()
        self.choose(self.public, ['模拟甲', '公用', '0012', '启用'])
        requests = []
        self.page.on('request', lambda r: requests.append(r) if r.url.endswith('/api/import/preview') else None)
        self.page.evaluate("""() => {
            const read = FileReader.prototype.readAsDataURL;
            FileReader.prototype.readAsDataURL = function(file) {
                window.resumeRead = () => read.call(this, file);
            };
        }""")
        self.check.click()
        self.page.locator('#import-date').fill(self.recent)
        self.page.evaluate('() => window.resumeRead()')
        expect(self.dialog).not_to_have_attribute('aria-busy', 'true')
        self.assertFalse(requests)
        self.assertFalse(self.commit.count())

    def test_response_cannot_leak_into_a_replacement_dialog(self):
        self.open()
        self.choose(self.public, ['模拟甲', '公用', '0012', '启用'])

        def switch_dialog(route):
            self.page.evaluate("() => importDialog('departments')")
            route.continue_()

        self.page.route('**/api/import/preview', switch_dialog)
        self.preview()
        self.assertNotIn('模拟甲', self.result.inner_text())
        self.assertFalse(self.commit.count())
