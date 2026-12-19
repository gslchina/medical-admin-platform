import unittest
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import expect

import browser_workflow
from medical_admin.office import Office


class WorkbenchOptimizations(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof

    def people(self, prefix, count):
        self.store.apply([
            dict(entity='people', effective=self.old, data=dict(
                employee_no=f'{prefix}{i:04}', name=f'{prefix}合成医生{i}', category='医生',
                department=self.a, status='在职'))
            for i in range(count)
        ])
        self.page.reload()
        self.page.evaluate("location.hash='data/people'")
        expect(self.page.locator('#search')).to_be_visible()

    def exported_first_column(self, entity):
        with self.page.expect_download(timeout=20000) as download:
            with self.page.expect_response(lambda r: '/api/export' in r.url, timeout=18000) as request:
                self.page.locator('[data-action=export]').click()
            self.assertEqual(request.value.status, 200, '导出筛选结果应生成 Excel')
        file = Path(self.temp.name) / f'{entity}.xlsx'
        download.value.save_as(file)
        book = load_workbook(file, read_only=True)
        self.addCleanup(book.close)
        return [row[0] for row in book.active.iter_rows(min_row=2, values_only=True)]

    def test_large_filtered_people_export_contains_all_matches(self):
        self.people('TDDP', 1710)
        self.page.locator('#search').fill('TDDP')
        expect(self.page.locator('#row-count')).to_have_text('1710 条记录')
        self.assertCountEqual(self.exported_first_column('people'), [f'TDDP{i:04}' for i in range(1710)])

    def test_large_bed_detail_export_preserves_all_bed_numbers(self):
        ward = self.save('wards', dict(name='合成明细病区', building='测试楼', floor='1层',
                                      count_mode='床位明细', status='启用'), self.old)
        self.store.apply([
            dict(entity='beds', effective=self.old, data=dict(
                number=f'{i:05}', ward=ward, department=self.a))
            for i in range(1710)
        ])
        self.page.reload()
        self.page.evaluate("location.hash='beds/beds'")
        expect(self.page.locator('#row-count')).to_have_text('1710 条记录')
        self.assertCountEqual(self.exported_first_column('beds'), [f'{i:05}' for i in range(1710)])

    def office_checklist(self, with_item=False):
        office = Office(self.store)
        item = dict(title='合成排班复核', kind='tasks', status='进行中', priority='中', date=self.now)
        result = office.change(dict(action='save', item=item, revision=office.read()['revision']))
        identifier = result['items'][0]['id']
        if with_item:
            office.change(dict(action='checklist-add', id=identifier, text='核对排班',
                               revision=result['revision']))
        self.page.reload()
        self.page.locator('#nav a[href="#office"]').click()
        task = self.page.locator(f'[data-office-item="{identifier}"]')
        task.locator('summary').click()
        return office, identifier, task, task.get_by_role('region', name='子项清单')

    def test_single_window_checklist_save_can_be_followed_by_bed_creation(self):
        ward = self.save('wards', dict(name='合成病区', building='测试楼', floor='1层',
                                      count_mode='床位明细', status='启用'), self.old)
        _, _, task, section = self.office_checklist()
        section.get_by_role('textbox', name='子项内容').fill('待核对名单')
        section.get_by_role('button', name='添加子项').click()
        expect(task.locator('.office-checklist-progress')).to_contain_text('0 / 1')
        self.page.evaluate("location.hash='beds/beds'")
        self.page.locator('[data-action=generate-beds]').click()
        self.page.locator('#bed-ward').select_option(ward)
        self.page.locator('#bed-dept').select_option(self.a)
        self.page.locator('#bed-count').fill('1')
        self.page.locator('#bed-prefix').fill('REVIEW-')
        with self.page.expect_response(lambda r: r.url.endswith('/api/save')) as response:
            self.page.locator('#bed-generate').click()
        self.assertEqual(response.value.status, 200, '同窗口的办公保存应同步医疗写入版本')
        expect(self.page.locator('#list-table')).to_contain_text('REVIEW-001')

    def test_checklist_conflict_allows_in_place_retry_with_drafts(self):
        office, identifier, task, section = self.office_checklist(with_item=True)
        child = section.get_by_role('textbox', name='子项内容')
        note = task.locator('textarea[name=note]')
        checkbox = section.get_by_role('checkbox', name='核对排班')
        child.fill('尚未提交的子项')
        note.fill('尚未提交的备注')
        office.change(dict(action='note', id=identifier, text='另一窗口更新了记录',
                           revision=office.read()['revision']))
        with self.page.expect_response(lambda r: r.url.endswith('/api/office')) as first:
            checkbox.click()
        self.assertEqual(first.value.status, 409)
        expect(checkbox).not_to_be_checked()
        expect(section.get_by_role('status')).to_contain_text('数据已变化')
        expect(task.locator('.office-timeline')).to_contain_text('另一窗口更新了记录')
        expect(child).to_have_value('尚未提交的子项')
        expect(note).to_have_value('尚未提交的备注')
        with self.page.expect_response(lambda r: r.url.endswith('/api/office')) as retry:
            checkbox.click()
        self.assertEqual(retry.value.status, 200)
        expect(checkbox).to_be_checked()
        self.assertEqual(office.read()['items'][0]['notes'][0]['text'], '另一窗口更新了记录')

    def test_failed_asof_request_restores_displayed_and_export_date(self):
        self.page.evaluate("location.hash='data/backups'")
        export = self.page.locator('a[href^="/api/report?kind=beds"]')
        expect(export).to_have_attribute('href', '/api/report?kind=beds&date='+self.now)
        path = '**/api/state?date='+self.old
        self.page.route(path, lambda route: route.fulfill(status=500, json={'error': '合成快照读取失败'}))
        self.page.locator('#asof').evaluate(
            "(e,date)=>{e.value=date;e.dispatchEvent(new Event('change'))}", self.old)
        expect(self.page.locator('#toast')).to_have_text('合成快照读取失败')
        expect(self.page.locator('#asof')).to_have_value(self.now)
        expect(self.page.locator('#footer-date')).to_contain_text(self.now)
        expect(export).to_have_attribute('href', '/api/report?kind=beds&date='+self.now)

    def test_late_failed_asof_request_does_not_toast_on_latest_snapshot(self):
        stale = []
        self.page.route('**/api/state?date='+self.old, lambda route: stale.append(route))
        self.page.locator('#asof').evaluate(
            "(e,date)=>{e.value=date;e.dispatchEvent(new Event('change'))}", self.old)
        self.asof(self.recent)
        self.assertEqual(len(stale), 1)
        stale[0].fulfill(status=500, json={'error': '过期请求失败'})
        self.page.evaluate('()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))')
        expect(self.page.locator('#asof')).to_have_value(self.recent)
        self.assertFalse(self.page.locator('#toast').is_visible())

    def test_current_office_department_choices_load_without_full_medical_snapshot(self):
        identifier = self.save('departments', dict(name='医务科今日合成', category='职能', status='启用'), self.now)
        self.asof(self.old)
        requests = []
        self.page.on('request', lambda req: requests.append(req.url))
        self.page.locator('#nav a[href="#office"]').click()
        expect(self.page.locator('#office-department option[value="'+identifier+'"]')).to_have_text('医务科今日合成')
        self.assertFalse(any('/api/state?' in path for path in requests),
                         '日常办公进入时不需要请求全院医疗快照')
        expect(self.page.locator('#footer-date')).to_contain_text(self.now)

    def test_people_search_and_selection_work_across_bounded_pages(self):
        self.people('TDDG', 260)
        rows = self.page.locator('#list-table tbody tr')
        expect(self.page.locator('#row-count')).to_have_text('261 条记录')
        self.assertLess(rows.count(), 261, '大列表不应一次渲染全部匹配行')
        original_row = self.page.locator('#list-table tbody tr').filter(has_text='测试医生')
        original_row.get_by_role('checkbox').check()
        self.page.get_by_role('button', name='下一页').click()
        expect(self.page.locator('#list-table')).to_contain_text('TDDG0259')
        self.page.get_by_role('button', name='上一页').click()
        expect(original_row.get_by_role('checkbox')).to_be_checked()
        self.page.locator('#search').fill('TDDG0259')
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text('TDDG0259')
