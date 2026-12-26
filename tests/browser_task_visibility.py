"""What the operator can see, in addition to which element owns keyboard focus."""
import json
import unittest

from playwright.sync_api import expect

import browser_workflow as bw
from medical_admin.office import Consultations, Training
from medical_admin.quality import Quality
from medical_admin.technology import Technology


class TaskVisibility(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def open_page(self, route, width=512, height=384):
        # CSS viewport sizes match the separate Chrome 200% visual review.
        self.page.set_viewport_size(dict(width=width, height=height))
        self.page.goto(self.url + '/#' + route)
        self.page.reload()

    def tab_to(self, element):
        for _ in range(48):
            self.page.keyboard.press('Tab')
            if element.evaluate('e => e === document.activeElement'):
                return
        self.fail(f'Unreachable by Tab: {element}')

    def assert_exposed(self, element):
        # to_be_visible() alone succeeds under sticky bars and outside overflow clips.
        self.page.evaluate('() => new Promise(resolve => requestAnimationFrame(resolve))')
        hidden = element.evaluate("""e => {
            const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
            return [[x,y],[x,r.top+2],[x,r.bottom-2],[r.left+2,y],[r.right-2,y]]
                .filter(([a,b]) => !e.contains(document.elementFromPoint(a,b)));
        }""")
        self.assertEqual(hidden, [], str(element))

    def test_reverse_tab_keeps_time_conclusion_below_actions(self):
        service = Quality(self.store)
        task = dict(month='2026-11', due='2026-11-25', mode='direct', kind='running',
                    source='合成清单', method='mixed', inspectors=[], rate='100',
                    rows=[dict(ref='QC-0001', dept='内科', event='01')])
        plan = service.change(dict(task, action='preview'))
        service.change(dict(task, action='publish', seed=plan['settings']['seed'],
                            workRevision=plan['workRevision'], fingerprint=plan['fingerprint']))
        self.page.clock.set_fixed_time('2026-11-16T04:00:00Z')
        self.open_page('quality', 720, 450)
        self.page.locator('.mq-todo').first.click()
        self.page.locator('button[data-view=time]').click()
        status = self.page.locator('.mq-run-time:not([hidden]) .qcf-status')
        self.tab_to(status)
        self.assert_exposed(status)
        for key in ('Tab', 'Shift+Tab'):
            for _ in range(6):
                self.page.keyboard.press(key)
        expect(status).to_be_focused()
        expect(status).to_have_value('')
        self.assert_exposed(status)

    def test_return_from_contacts_restores_expanded_directory_and_button(self):
        self.open_page('departments')
        loc = self.page.locator
        toggle = loc('[data-workspace-directory-toggle]')
        toggle.click()
        loc('#department-search').fill('外')
        loc('#department-search').press('Enter')
        loc('.workspace-tabs [data-workspace-tab=contacts]').click()
        action = loc('[data-workspace-related=contacts]')
        action.evaluate('e => window.scrollBy(0, e.getBoundingClientRect().top - innerHeight * .6)')
        self.assert_exposed(action)
        action.press('Enter')
        loc('[data-return-department]').press('Enter')
        expect(action).to_be_focused()
        expect(loc('#workspace-title')).to_have_text('外科')
        expect(loc('#department-search')).to_have_value('外')
        self.assert_exposed(action)
        expect(toggle).to_have_attribute('aria-expanded', 'true')
        expect(loc('#department-search')).to_be_visible()

    def attach(self, ids, name='rows.json'):
        items = [dict(id=key, title=f'合成事项 <{i}>', status='进行中', kind='tasks',
                      date='2026-11-01', priority='中') for i, key in enumerate(ids)]
        self.page.locator('#office-import-file').set_input_files(dict(name=name, mimeType='application/json',
            buffer=json.dumps(dict(version=1, items=items), ensure_ascii=False).encode('utf-8')))

    def preview(self, ids):
        self.open_page('data/exchange', 640, 360)
        loc = self.page.locator
        loc('[data-office=import]').click()
        self.attach(ids)
        loc('#office-import-preview').press('Enter')
        result = loc('#office-import-result')
        expect(result.locator('li')).to_have_count(len(ids))
        return result

    def test_import_preview_exposes_title_before_confirmation(self):
        result = self.preview(['0001'])
        title = result.locator('li p').first
        expect(title).to_contain_text('合成事项 <0>')
        self.assert_exposed(title)
        expect(result.locator('p').first).to_be_focused()
        self.assert_exposed(result.locator('p').first)
        self.page.keyboard.press('Tab')
        expect(result.locator('summary')).to_be_focused()
        self.page.keyboard.press('Tab')
        confirm = result.locator('#office-import-confirm')
        expect(confirm).to_be_focused()
        self.assert_exposed(confirm)

    def test_last_invalid_row_is_explained_without_permitting_import(self):
        result = self.preview(['0001', '0002', '0003', '0002'])
        expect(result.locator('#office-import-confirm')).to_have_count(0)
        alert = result.locator('[role=alert]')
        expect(alert).to_contain_text('阻断')
        self.assert_exposed(alert)
        self.assertIn('第 4 行', alert.inner_text())
        self.assertIn('编号缺失或重复', alert.inner_text())
        expect(result.locator('li').first).to_contain_text('第 1 行')

    def test_batch_error_without_a_matching_row_does_not_blame_the_first_record(self):
        report = dict(added=1, skipped=0, pending=0, conflicts=0, blocked=True,
                      graph_error='合成关联错误 <上级记录>', rows=[dict(row=1, id='0001', action='add')])
        self.page.route('**/api/office/import/preview',
                        lambda route: route.fulfill(json=dict(items=[], report=report)), times=1)
        result = self.preview(['0001'])
        alert = result.locator('[role=alert]')
        expect(alert).to_contain_text(report['graph_error'])
        expect(alert).not_to_contain_text('第 1 行')
        self.assert_exposed(alert)
        expect(result.locator('#office-import-confirm')).to_have_count(0)

    def test_changing_file_during_preview_does_not_show_or_focus_old_results(self):
        self.open_page('data/exchange', 512, 384)
        p = self.page
        p.locator('[data-office=import]').click()
        self.attach(['0001'])
        held = []
        p.route('**/api/office/import/preview', held.append, times=1)
        button = p.locator('#office-import-preview')
        with p.expect_request('**/api/office/import/preview'):
            button.click()
        try:
            expect(p.locator('#utility')).to_have_attribute('aria-busy', 'true')
            self.attach(['0002'], name='next.json')
            p.locator('#office-import-file').focus()
        finally:
            held[0].continue_()
        expect(button).to_be_enabled()
        expect(p.locator('#office-import-file')).to_be_focused()
        result = p.locator('#office-import-result')
        expect(result).to_be_empty()
        button.click()
        expect(result.locator('li')).to_contain_text('0002')
        expect(result.locator('p').first).to_be_focused()
        self.assert_exposed(result.locator('li p').first)

    def check_action(self, row, columns):
        button = row.locator('td:last-child button').last
        self.tab_to(button)
        table = row.locator('xpath=ancestor::table[1]')
        count = row.locator('td').count()
        expect(table.get_by_role('columnheader')).to_have_count(count)
        expect(row.get_by_role('cell')).to_have_count(count)
        self.assertTrue(table.evaluate("""t => document.documentElement.scrollWidth <= innerWidth &&
            t.parentElement.scrollWidth <= t.parentElement.clientWidth + 1"""))
        self.assert_exposed(button)
        for index in columns:
            self.assert_exposed(row.locator('td').nth(index))
        self.page.keyboard.press('Enter')
        self.page.locator('dialog[open]').wait_for()
        self.page.keyboard.press('Escape')
        expect(button).to_be_focused()
        self.assert_exposed(button)
        for index in columns:
            self.assert_exposed(row.locator('td').nth(index))

    def test_person_number_name_and_actions_stay_together(self):
        self.save('people', dict(employee_no='000107', name='合成测试人员', category='医生',
                                 department=self.a, status='在职'), self.old)
        self.open_page('data/people')
        self.page.locator('#search').fill('000107')
        row = self.page.locator('#list-table tbody tr').filter(has_text='000107')
        self.check_action(row, [1, 2])
        self.page.keyboard.press('Shift+Tab')
        details = row.locator('td:last-child [data-detail]')
        expect(details).to_be_focused()
        self.assert_exposed(details)
        self.assert_exposed(row.locator('[data-column=employee_no]'))
        for width in (512, 1024):
            self.page.set_viewport_size(dict(width=width, height=768))
            self.assertTrue(row.locator('[data-column=employee_no]').evaluate("""e => {
                const r = document.createRange();
                r.selectNodeContents(e);
                return r.getClientRects().length === 1 && e.scrollWidth <= e.clientWidth + 1;
            }"""))

    def test_training_second_row_action_keeps_its_own_topic(self):
        service = Training(self.store)
        for title in ('合成重点培训 · 全院基础技能分场考核与补考', '合成季度业务培训'):
            service.change(dict(action='task', revision=service.read()['revision'],
                                entry=dict(title=title, department=self.a),
                                first_session=dict(date=self.now, count=32)))
        self.open_page('people/training')
        self.page.locator('#training-query').focus()
        self.check_action(self.page.locator('.training-table tbody tr').nth(1), [0])

    def test_discussed_case_keeps_full_number_and_department_next_to_view(self):
        service = Consultations(self.store)
        entry = dict(kind='MDT', department=self.a, planned=self.now, actual=self.now, status='已举行',
                     time='09:30', location='合成讨论室', invited=[self.b], notified=[self.b],
                     attended=[self.b], people=[self.person],
                     cases=[dict(number=n, discussed=n != '0039') for n in ('0038', '0039', '0040')])
        service.change(dict(action='save', revision=service.read()['revision'], entry=entry))
        self.open_page('consultations')
        self.page.locator('[data-consult-metric=cases]').click()
        self.page.locator('#consult-query').fill('0040')
        row = self.page.locator('.consult-table tbody tr')
        expect(row).to_have_count(1)
        expect(row.locator('td').nth(2)).to_contain_text('0040')
        self.check_action(row, [0, 1, 2])

    def test_technology_project_keeps_department_next_to_view(self):
        service = Technology(self.store)
        key = service.change(dict(action='catalog', revision=service.read()['revision'],
            entry=dict(code='0001', name='合成技术项目 · 多科室联合评估与规范化操作', category='分级手术')))['id']
        for dept in (self.a, self.b):
            service.change(dict(action='project', revision=service.read()['revision'],
                entry=dict(technology=key, department=dept, owner=self.person, applied=self.old, due=self.now)))
        self.open_page('technology')
        self.page.locator('#mt-query').focus()
        self.check_action(self.page.locator('.mt-table tbody tr').filter(has_text='外科'), [0])
