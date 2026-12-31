# tests/browser_ward_views.py
import unittest

from playwright.sync_api import expect

import browser_workflow


class WardViews(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save

    def open_workspace(self):
        self.page.evaluate("location.hash='beds/workspace'")
        expect(self.page.locator('#ward-directory')).to_be_visible()

    def test_workspace_lists_every_bed_without_write_controls(self):
        building = self.save('buildings', dict(name='1号楼', floors=10, status='启用'), self.old)
        ward = self.save('wards', dict(
            name='一病区', building='1号楼', building_id=building, floor='3层',
            status='启用', count_mode='床位明细'), self.old)
        for number in ['001', '002', '003', '004', '005', '006']:
            self.save('beds', dict(number=number, ward=ward, department=self.b, room='301'), self.old)
        self.page.reload()
        self.open_workspace()
        record = self.page.locator('#ward-record')
        expect(record).to_contain_text('一病区')
        expect(record.locator('[data-ward-open]')).to_contain_text('6')
        for number in ['001', '002', '003', '004', '005', '006']:
            expect(record).to_contain_text(number)
        workspace = self.page.locator('#ward-directory, #ward-record')
        for selector in (
            '[data-new]', '[data-edit]', '[data-action=bulk]', '[data-action=generate-beds]',
            '[data-bed-maintain]', '[data-action=bed-summary]', 'input[type=checkbox]',
        ):
            expect(workspace.locator(selector)).to_have_count(0)
        expect(record.locator('[data-detail]')).to_have_count(0)

    def test_quantity_ward_shows_ledger_not_bed_editor(self):
        self.save('buildings', dict(name='2号楼', floors=12, status='启用'), self.old)
        ward = self.save('wards', dict(
            name='二病区', building='2号楼', floor='5层', status='启用', count_mode='数量台账'), self.old)
        self.save('allocations', dict(ward=ward, department=self.b, count=5), self.old)
        self.save('beds', dict(number='201', ward=ward, department=self.b, room='501'), self.old)
        self.save('wards', dict(
            name='停用病区', building='2号楼', floor='6层', status='停用', count_mode='床位明细'), self.old)
        self.page.reload()
        self.open_workspace()
        self.page.locator('[data-ward-select]').filter(has_text='二病区').click()
        record = self.page.locator('#ward-record')
        expect(record).to_contain_text('数量台账')
        expect(record).to_contain_text('台账张数')
        expect(record).to_contain_text('5')
        expect(record).to_contain_text('外科')
        expect(record.locator('[data-new], [data-edit], [data-bed-maintain]')).to_have_count(0)
        disabled = self.page.locator('[data-ward-select]').filter(has_text='停用病区')
        expect(disabled).to_contain_text('停用，不计入统计')

    def test_two_views_keep_legacy_maintenance_selectors(self):
        ward = self.save('wards', dict(
            name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        self.save('beds', dict(number='001', ward=ward, department=self.b, room='301'), self.old)
        self.page.reload()
        self.open_workspace()
        switch = self.page.locator('[aria-label="病区与床位视图"]')
        expect(switch.get_by_role('button', name='工作区', exact=True)).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-tab=wards]')).to_have_count(0)
        switch.get_by_role('button', name='维护', exact=True).click()
        expect(self.page.locator('#list-table')).to_be_visible()
        expect(self.page.locator('[data-tab=beds]')).to_have_attribute('aria-pressed', 'true')
        expect(self.page.locator('[data-tab=wards]')).to_be_visible()
        expect(self.page.locator('[data-action=generate-beds]')).to_be_visible()
        expect(switch.get_by_role('button', name='维护', exact=True)).to_have_attribute('aria-pressed', 'true')
        self.page.evaluate("location.hash='beds'")
        expect(self.page.locator('[data-tab=wards]')).to_be_visible()
        expect(self.page.locator('#list-table')).to_be_visible()
        self.page.evaluate("location.hash='beds/summary'")
        expect(self.page.locator('#bed-summary')).to_be_visible()
        self.page.evaluate("location.hash='data/buildings'")
        expect(self.page.locator('#list-table')).to_be_visible()
        self.assertEqual(self.page.evaluate('() => page'), 'data')

    def test_maintenance_url_restores_ward_scope(self):
        first = self.save('wards', dict(name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        second = self.save('wards', dict(name='二病区', building='2号楼', floor='5层', status='启用', count_mode='床位明细'), self.old)
        self.save('beds', dict(number='101', ward=first, department=self.a, room='301'), self.old)
        self.save('beds', dict(number='102', ward=first, department=self.b, room='302'), self.old)
        self.save('beds', dict(number='201', ward=second, department=self.b, room='501'), self.old)
        self.page.reload()
        self.page.evaluate("hash => location.hash = hash", f"beds/beds?ward={first}&department={self.a}")
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        expect(self.page.locator('#list-table')).to_contain_text('101')
        expect(self.page.locator('#list-table')).not_to_contain_text('201')
        self.page.reload()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        self.page.locator('[data-tab=beds]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(3)
        self.assertNotIn('ward=', self.page.evaluate('() => location.hash'))

    def test_workspace_hospital_compare_is_read_only_and_summary_route_stays(self):
        self.w1 = self.save('wards', dict(name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        self.w2 = self.save('wards', dict(name='二病区', building='2号楼', floor='5层', status='启用', count_mode='数量台账'), self.old)
        self.save('allocations', dict(ward=self.w2, department=self.b, count=5), self.old)
        for ward, number in ((self.w1, '101'), (self.w1, '102'), (self.w2, '201'), (self.w2, '202')):
            self.save('beds', dict(number=number, ward=ward, department=self.b, room='房间'+number), self.old)
        self.page.reload()
        self.open_workspace()
        self.page.get_by_role('button', name='全院对照', exact=True).click()
        hospital = self.page.locator('#ward-hospital')
        expect(hospital).to_contain_text('共 7 张')
        expect(hospital).to_contain_text('床号待补齐 3 张')
        expect(hospital).to_contain_text('数量台账')
        expect(hospital.locator('[data-bed-maintain], [data-edit], [data-new]')).to_have_count(0)
        self.page.evaluate("location.hash='beds/summary'")
        expect(self.page.locator('#bed-summary')).to_contain_text('共 7 张')
        expect(self.page.locator('#bed-summary [data-bed-maintain]')).not_to_have_count(0)

    def test_maintenance_accessible_description_matches_the_section(self):
        self.save('wards', dict(name='一病区', building='1号楼', floor='3层', status='启用', count_mode='床位明细'), self.old)
        self.page.reload()
        expectations = {
            'beds/wards': '维护病区档案。',
            'beds/beds': '按床号维护开放床位。',
            'beds/allocations': '按病区和科室维护数量台账。',
            'beds/summary': '对照开放张数和已登记床号。',
            'beds/config?section=buildings': '维护楼幢。',
            'beds/config?section=approved': '维护全院核定。',
        }
        for route, subtitle in expectations.items():
            self.page.evaluate("hash => location.hash = hash", route)
            expect(self.page.locator('#page-title')).to_have_attribute('aria-description', subtitle)
        self.page.evaluate("location.hash='beds/wards'")
        expect(self.page.locator('#search')).to_have_attribute('placeholder', '搜索病区或别称')
        self.page.evaluate("location.hash='beds/beds'")
        expect(self.page.locator('#search')).to_have_attribute('placeholder', '搜索床号、房间或科室')
        self.open_workspace()
        expect(self.page.locator('#page-title')).to_have_attribute('aria-description', '按楼幢查看病区、床位与科室分配。')
        self.page.set_viewport_size({'width': 1024, 'height': 900})
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
