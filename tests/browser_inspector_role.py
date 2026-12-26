"""Maintain the additional inspector role through the existing personnel workspace."""
import unittest

from playwright.sync_api import expect

import browser_workflow


class InspectorRoleBrowser(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    edit = browser_workflow.WorkflowBrowser.edit
    field = browser_workflow.WorkflowBrowser.field
    submit = browser_workflow.WorkflowBrowser.submit
    record = browser_workflow.WorkflowBrowser.record
    open_person_change = browser_workflow.WorkflowBrowser.open_person_change

    def test_edit_filter_transfer_and_end_inspector_duty(self):
        self.edit()
        role = self.page.locator('#editor select[name=qc_role]')
        expect(role).to_be_visible()
        expect(role).to_have_value('')
        role.select_option('科室质控员')
        for width in (1920, 1440, 1280, 1024, 512):
            with self.subTest(width=width):
                self.page.set_viewport_size(dict(width=width, height=900 if width > 512 else 450))
                role.scroll_into_view_if_needed()
                self.assertTrue(role.evaluate("""e => {
                    const rect = e.getBoundingClientRect(), form = e.closest('dialog');
                    return rect.left >= 0 && rect.right <= innerWidth &&
                           form.scrollWidth <= form.clientWidth + 1;
                }"""))
        self.page.set_viewport_size(dict(width=1024, height=900))
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('兼任身份')
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(self.record()['employee_no'], '0001')
        self.assertEqual(self.record()['position'], '无')
        self.assertEqual(self.record()['qc_role'], '科室质控员')
        self.assertEqual(self.record(at=self.recent)['qc_role'], '')
        self.page.locator('#search').fill('科室质控员')
        expect(self.page.locator('#list-table tbody tr')).to_contain_text('0001')
        expect(self.page.locator('#list-table td[data-column=status] .subtext')).to_have_text('科室质控员')
        self.page.locator('#search').fill('')
        self.open_person_change('department')
        expect(role).to_be_visible()
        self.field('department').select_option(self.a)
        self.submit()
        self.assertEqual(self.record()['department'], self.a)
        self.assertEqual(self.record()['qc_role'], '科室质控员')
        expect(self.page.locator('#detail .details')).to_contain_text('科室质控员')
        self.page.locator('#detail [data-person-change=status]').click()
        expect(role).to_be_visible()
        self.field('status').select_option('退休')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#form-error')).to_contain_text('无兼任')
        role.select_option(label='无兼任')
        self.submit()
        self.assertEqual((self.record()['status'], self.record()['qc_role']), ('退休', ''))

    def test_professional_action_is_independent_of_director(self):
        self.open_person_change('professional')
        role = self.page.locator('#editor select[name=qc_role]')
        expect(role).to_be_visible()
        role.select_option('科室质控员')
        self.field('position').select_option('科主任')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#form-error')).to_contain_text('科主任')
        self.assertEqual(self.record()['qc_role'], '')
        self.field('position').select_option('副主任')
        self.submit()
        self.assertEqual((self.record()['position'], self.record()['qc_role']), ('副主任', '科室质控员'))
