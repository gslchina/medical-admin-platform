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
