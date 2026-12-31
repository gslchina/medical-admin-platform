import unittest

from playwright.sync_api import expect
import browser_workflow
from medical_admin.office import Office


class OperationSafety(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof

    def go(self, route):
        self.page.evaluate('route => location.hash=route', route)

    def test_full_backup_scope_and_restore_confirmation_are_independent_of_view_date(self):
        self.asof(self.old)
        self.go('office')
        expect(self.page.locator('#actions [data-office=new]')).to_be_visible()
        expect(self.page.locator('[data-office=backup]')).to_have_count(0)
        self.go('data/backups')
        expect(self.page.locator('#backup-list')).to_be_visible()
        expect(self.page.locator('[data-action=backup]')).to_contain_text('完整业务备份')
        for field in ('人员', '通讯录', '历史', '附件'):
            expect(self.page.locator('#content')).to_contain_text(field)
        expect(self.page.locator('#historical')).not_to_be_visible()
        expect(self.page.locator('#asof')).not_to_be_visible()
        expect(self.page.locator('#footer-date')).not_to_contain_text(self.old)
        self.page.locator('[data-action=restore]').click()
        self.page.locator('#restore-file').set_input_files(dict(name='合成原始副本.sqlite3',
             mimeType='application/octet-stream', buffer=b'synthetic'))
        before = self.store.history()
        prompts = []
        self.page.once('dialog', lambda d: (prompts.append(d.message), d.dismiss()))
        self.page.locator('#restore-confirm').click()
        self.assertEqual(len(prompts), 1)
        for part in ('合成原始副本.sqlite3', '替换', '附件', '备份当前'):
            self.assertIn(part, prompts[0])
        self.assertEqual(before, self.store.history())

    def test_exchange_groups_template_preview_and_snapshot_by_entity(self):
        self.go('data/exchange')
        for entity in ('departments', 'wards', 'people', 'buildings', 'allocations',
                       'beds', 'rotations', 'contacts', 'activities'):
            row = self.page.locator(f'[data-exchange="{entity}"]')
            expect(row.locator(f'[data-import="{entity}"]')).to_be_visible(timeout=1200)
            expect(row.locator('a[href*="template=1"]')).to_have_count(1)
            expect(row.locator(f'a[href$="date={self.now}"]:not([href*="template"])')).to_have_count(1)

    def test_people_select_page_filter_clear_and_commit_match_preview(self):
        ids = self.store.apply([dict(entity='people', effective=self.old, data=dict(
            employee_no=f'B{i:04}', name=f'批量人员{i:03}', category='医生', department=self.a,
            status='在职')) for i in range(201)])['ids']
        self.page.reload()
        self.go('data/people')
        self.page.locator('#search').fill('批量人员')
        header = self.page.locator('#select-all')
        header.press('Space')
        expect(header).to_be_checked()
        expect(header).to_be_focused()
        selected = self.page.locator('#selection-count')
        expect(selected).to_contain_text('已选 200 条')
        self.page.locator('[data-list-page="1"]').click()
        expect(header).not_to_be_checked()
        expect(self.page.locator('.selection:checked')).to_have_count(0)
        self.page.get_by_role('button', name='选中全部 201 条').click()
        expect(selected).to_contain_text('已选 201 条')
        self.page.locator('#clear-selection').click()
        expect(selected).to_contain_text('已选 0 条')
        header.check()
        self.page.locator('#search').fill('批量人员00')
        expect(selected).to_contain_text('已选 0 条')
        header.check()
        self.page.locator('#search').fill('')
        expect(selected).to_contain_text('已选 10 条')
        self.assertTrue(header.evaluate('el=>el.indeterminate'))
        self.page.locator('[data-action=bulk]').click()
        expect(self.page.locator('#bulk-preview')).to_contain_text('B0009')
        expect(self.page.locator('#bulk-preview')).not_to_contain_text('B0010')
        expect(self.page.locator('#bulk-preview li').last).to_have_css('list-style-position', 'inside')
        self.page.locator('#bulk-dept').select_option(self.b)
        self.page.once('dialog', lambda d: d.accept())
        self.page.locator('#bulk-save').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        people = self.store.current(self.now)['people']
        self.assertEqual([i for i in ids if people[i]['department'] == self.b], ids[:10])

    def test_beds_select_only_visible_page_then_individual_toggle(self):
        ward = self.save('wards', dict(name='批量病区', building='测试楼', floor='1层',
                                      count_mode='床位明细', status='启用'), self.old)
        self.store.apply([dict(entity='beds', effective=self.old, data=dict(
            number=f'{i:04}', ward=ward, department=self.a)) for i in range(201)])
        self.page.reload()
        self.go('beds/beds')
        self.page.locator('#select-all').check()
        expect(self.page.locator('#selection-count')).to_contain_text('已选 200 条')
        self.page.locator('.selection').first.uncheck()
        self.assertTrue(self.page.locator('#select-all').evaluate('el=>el.indeterminate'))
        expect(self.page.locator('#selection-count')).to_contain_text('已选 199 条')
        self.page.locator('[data-list-page="1"]').click()
        self.page.locator('#select-all').check()
        expect(self.page.locator('#selection-count')).to_contain_text('已选 200 条')
        self.page.locator('#select-all').uncheck()
        expect(self.page.locator('#selection-count')).to_contain_text('已选 199 条')

    def test_retirement_and_rehire_filter_without_editing_contact(self):
        cid = self.save('contacts', dict(name='合成医生', kind='个人', person=self.person,
                                         status='启用', extra='值班 0071'), self.old)
        raw = self.store.current(self.recent)['people'][self.person]
        self.save('people', dict(raw, status='退休'), self.recent, self.person)
        self.save('people', dict(raw, status='退休返聘'), self.now, self.person)
        self.asof(self.recent)
        self.go('contacts')
        row = self.page.locator(f'[data-contact-row="{cid}"]')
        expect(row).to_contain_text('退休')
        self.page.locator('#status-filter').select_option('启用')
        expect(row).to_have_count(0)
        self.asof(self.old)
        expect(row).to_be_visible()
        self.asof(self.now)
        expect(row).to_be_visible()
        self.assertEqual(self.store.current(self.recent)['contacts'][cid]['status'], '启用')

    def test_unconfigured_zero_and_positive_approved_beds_in_all_views(self):
        setting = self.save('settings', dict(name='全院核定', approved_beds=0), self.recent)
        self.save('settings', dict(name='全院核定', approved_beds=8), self.now, setting)
        ward = self.save('wards', dict(name='床位核对', building='测试楼', floor='1层',
                                      count_mode='床位明细', status='启用'), self.old)
        self.save('beds', dict(number='003', ward=ward, department=self.a), self.old)
        for at, label in [(self.old, '未配置'), (self.recent, '0 张'), (self.now, '8 张')]:
            self.go('dashboard')
            self.asof(at)
            expect(self.page.locator('.bed-stat .metric-content strong')).to_contain_text('1')
            expect(self.page.locator('.approved-value')).to_have_text(label)
            for route, selector in [('beds/workspace', '.ward-approved'),
                                    ('beds/config?section=approved', '[data-approved-beds]'),
                                    ('data/exchange', '[data-approved-beds]')]:
                self.go(route)
                expect(self.page.locator(selector)).to_contain_text(label)

    def test_edit_completion_cancel_preserves_draft_and_confirm_finishes_once(self):
        office = Office(self.store)
        saved = office.change(dict(action='save', revision=office.read()['revision'], item=dict(
            title='合成工作', kind='tasks', date=self.now, priority='中', status='进行中')))
        identifier = saved['items'][0]['id']
        before = office.change(dict(action='checklist-add', id=identifier, text='核对 <A> 组',
                                    revision=saved['revision']))
        self.go('office')
        self.page.locator('.office-task summary').click()
        self.page.locator('[data-office-edit]').first.click()
        form = self.page.locator('#office-form')
        form.locator('[name=title]').fill('保留编辑草稿')
        form.locator('[name=status]').select_option('已完成')
        submit = form.locator('[type=submit]')
        submit.click()
        reminder = self.page.locator('.office-completion-reminder')
        expect(reminder).to_contain_text('核对 <A> 组')
        reminder.get_by_role('button', name='取消').click()
        expect(form.locator('[name=title]')).to_have_value('保留编辑草稿')
        self.assertEqual(office.read(), before)
        submit.click()
        self.page.keyboard.press('Escape')
        expect(form).to_be_visible()
        self.assertEqual(office.read(), before)
        submit.click()
        reminder.get_by_role('button', name='仍然办结').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        after = office.read()
        self.assertEqual(after['revision'], before['revision'] + 1)
        self.assertEqual(after['items'][0]['title'], '保留编辑草稿')
        self.assertTrue(after['items'][0]['completed_at'])
        self.assertFalse(after['items'][0]['checklist'][0]['done'])
