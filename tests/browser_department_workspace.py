"""Department workspace checks using the existing isolated browser fixture."""

import os
import unittest
from pathlib import Path

from playwright.sync_api import expect

import browser_workflow


class DepartmentWorkspace(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof

    def test_dated_overview_and_drilldowns_share_the_department_scope(self):
        child = self.save('departments', dict(name='合成二级组', parent=self.a, category='临床',
                                              status='启用'), self.old)
        person = self.save('people', dict(employee_no='0420', name='合成脱岗人员', category='医生',
                                          department=child, status='在职'), self.old)
        self.save('activities', dict(person=person, kind='请假', start=self.old, end=self.recent,
                                     destination='合成请假事项', off_duty='脱岗', status='有效'), self.old)
        parent = self.store.current(self.old)['departments'][self.a]
        self.save('departments', dict(parent, locations='合成门诊楼 2 层'), self.old, self.a)
        self.page.reload()
        self.asof(self.old)
        self.page.locator('#nav a[href="#departments"]').click()
        overview = self.page.locator('.workspace-department-heading')
        expect(overview).to_contain_text('含下级汇总 · 直属 1 人')
        expect(overview).to_contain_text('位置：合成门诊楼 2 层')
        expect(overview.locator('time')).to_have_text(self.old)
        expect(self.page.locator('.workspace-tabs [data-workspace-tab=beds]')).to_have_attribute('aria-pressed', 'true')

        for scope, count in [('all', 2), ('on_duty', 1), ('off_duty', 1)]:
            metric = self.page.locator(f'[data-workspace-scope={scope}]')
            expect(metric.locator('strong')).to_have_text(f'{count} 人')
            metric.click()
            expect(metric).to_be_focused()
            expect(self.page.locator('#workspace-members .member-record')).to_have_count(count)
        expect(self.page.locator('#workspace-members')).to_contain_text('合成脱岗人员')

        self.page.locator(f'[data-workspace-department="{child}"]').click()
        expect(overview).to_contain_text('二级科室 · 上级 内科')
        expect(self.page.locator('.workspace-tabs [data-workspace-tab=people]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-workspace-scope=all]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('#workspace-members .member-record')).to_have_count(1)

    def test_related_pages_return_to_the_original_query_date_and_focus(self):
        ward = self.save('wards', dict(name='合成病区', building='合成住院楼', floor='3层',
                                       count_mode='床位明细', status='启用'), self.old)
        self.save('beds', dict(number='006', ward=ward, department=self.b), self.old)
        for department, name, number in [(self.a, '合成内科电话', '0006'), (self.b, '合成外科电话', '0007')]:
            self.save('contacts', dict(name=name, kind='公用', department=department,
                                       short_phone=number, status='启用'), self.old)
        self.page.reload()
        self.asof(self.recent)
        self.page.locator('#nav a[href="#contacts"]').click()
        self.page.locator('[data-contact-kind=other]').click()
        self.page.locator('#nav a[href="#departments"]').click()
        self.page.locator('#department-search').fill('外')
        self.page.locator(f'[data-workspace-department="{self.b}"]').click()
        self.page.locator('[data-workspace-scope=on_duty]').click()
        self.page.locator('.workspace-member-summary [data-workspace-tab=beds]').click()
        bed_link = self.page.locator('#workspace-pane [data-bed-maintain]')
        bed_link.click()
        expect(self.page.locator('#filter')).to_have_value(ward)
        expect(self.page.locator('#list-table')).to_contain_text('006')
        self.asof(self.old)
        back = self.page.locator('[data-return-department]')
        back.click()
        expect(self.page.locator('#asof')).to_have_value(self.recent)
        expect(self.page.locator('#workspace-title')).to_have_text('外科')
        expect(self.page.locator('#department-search')).to_have_value('外')
        expect(bed_link).to_be_focused()

        self.page.locator('.workspace-tabs [data-workspace-tab=people]').click()
        expect(self.page.locator('[data-workspace-scope=on_duty]')).to_have_attribute('aria-pressed', 'true')
        person_link = self.page.locator(f'[data-workspace-related=people][data-id="{self.person}"]')
        person_link.click()
        expect(self.page.locator('#editor')).to_be_visible()
        expect(self.page.locator('#filter')).to_have_value(self.b)
        self.page.keyboard.press('Escape')
        back.click()
        expect(person_link).to_be_focused()

        add_person = self.page.locator('[data-workspace-related=people]:not([data-id])')
        add_person.click()
        expect(self.page.locator('#editor')).to_be_visible()
        expect(self.page.locator('#editor [name=department]')).to_have_value(self.b)
        self.page.keyboard.press('Escape')
        back.click()
        expect(add_person).to_be_focused()

        self.page.locator('.workspace-tabs [data-workspace-tab=contacts]').click()
        contact_link = self.page.locator('[data-workspace-related=contacts]')
        contact_link.click()
        expect(self.page.locator('#filter')).to_have_value(self.b)
        expect(self.page.locator('#list-table')).to_contain_text('合成外科电话')
        expect(self.page.locator('#list-table')).not_to_contain_text('合成内科电话')
        back.click()
        expect(contact_link).to_be_focused()
        expect(self.page.locator('#department-search')).to_have_value('外')

    @unittest.skipUnless(os.environ.get('DEPARTMENT_SCREENSHOTS'), 'optional desktop review captures')
    def test_desktop_review_captures(self):
        output = Path(os.environ['DEPARTMENT_SCREENSHOTS'])
        output.mkdir(parents=True, exist_ok=True)
        since, viewed = '2026-12-01', '2026-12-08'
        parent = self.save('departments', dict(name='合成康复医学科', locations='合成门诊楼 2 层',
                                               category='临床', status='启用'), since)
        child = self.save('departments', dict(name='合成神经康复组', parent=parent, category='临床',
                                              status='启用'), since)
        self.save('departments', dict(name='合成肌骨康复组', parent=parent, category='临床', status='启用'), since)
        self.save('departments', dict(name='合成医学影像科', category='医技', status='启用'), since)
        for num, name, department, position in [
            ('T001', '合成负责人', parent, '科主任'),
            ('T002', '合成在岗人员', child, '科员'),
            ('T003', '合成脱岗人员', child, '科员'),
        ]:
            person = self.save('people', dict(employee_no=num, name=name, category='医生', grade='中级',
                                              department=department, status='在职', position=position), since)
            if department == parent:
                row = self.store.current(since)['departments'][parent]
                self.save('departments', dict(row, director=person), since, parent)
            elif num == 'T003':
                self.save('activities', dict(person=person, kind='请假', start=since, end='2026-12-10',
                                             destination='合成请假事项', off_duty='脱岗', status='有效'), since)
        for label, department, mode, count in [
            ('合成综合病区', parent, '床位明细', 3),
            ('合成康复病区', child, '数量台账', 5),
        ]:
            ward = self.save('wards', dict(name=label, building='合成住院楼', floor='3层',
                                           count_mode=mode, status='启用'), since)
            if mode == '数量台账':
                self.save('allocations', dict(ward=ward, department=department, count=count), since)
            for number in range(1, 4):
                self.save('beds', dict(number=f'{"A" if department == parent else "B"}{number:03d}',
                                      ward=ward, room='0301', department=department), since)
        self.page.reload()
        self.asof(viewed)
        self.page.locator('#nav a[href="#departments"]').click()
        self.page.locator(f'[data-workspace-department="{parent}"]').click()
        expect(self.page.locator('#workspace-bed-total')).to_have_text('8 张')
        for width, height in [(1920, 1080), (1440, 900), (1280, 800), (1024, 768)]:
            self.page.set_viewport_size({'width': width, 'height': height})
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            expect(self.page.locator('.workspace-member-summary')).to_be_in_viewport()
            self.page.screenshot(path=str(output / f'departments-{width}.png'), full_page=True)
        self.page.set_viewport_size({'width': 1440, 'height': 900})
        self.page.locator('[data-workspace-scope=off_duty]').click()
        expect(self.page.locator('#workspace-members .member-record')).to_have_count(1)
        self.page.screenshot(path=str(output / 'departments-people-1440.png'), full_page=True)


if __name__ == '__main__':
    unittest.main()
