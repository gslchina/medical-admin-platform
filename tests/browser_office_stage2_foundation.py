"""Verify the office search and receipt checks with a synthetic browser session."""
import base64
import unittest

from playwright.sync_api import expect

import browser_workflow
from medical_admin.office import Office


class OfficeStage2Foundation(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save

    def seed(self, title, kind='tasks', **fields):
        office = Office(self.store)
        return office.change(dict(action='save', revision=office.read()['revision'],
                                  item=dict(title=title, kind=kind, date=self.now,
                                            status='进行中', priority='中') | fields))

    def office_home(self):
        self.page.locator('#nav a[href="#office"]').click()
        expect(self.page.locator('#office-calendar')).to_be_visible()

    def test_search_matches_progress_notes_files_and_involved_departments(self):
        result = self.seed('合成追踪事项', owner='合成负责人', targets=[self.b])
        identifier = result['items'][0]['id']
        office = Office(self.store)
        result = office.change(dict(action='note', text='独有推进字串', id=identifier,
                                    revision=result['revision']))
        office.change(dict(action='upload', id=identifier, name='tracking-evidence.txt',
                           file=base64.b64encode(b'synthetic evidence').decode('ascii'),
                           reported=self.now, revision=result['revision']))
        self.seed('合成不相关事项', department=self.a)

        self.office_home()
        search = self.page.locator('#office-search')
        rows = self.page.locator('#office-list .office-task')
        for query in ('合成追踪事项', '合成负责人', '外科', '独有推进字串', 'TRACKING-EVIDENCE'):
            with self.subTest(query=query):
                search.fill(query)
                expect(rows).to_have_count(1)
                expect(rows.first.locator('summary')).to_contain_text('合成追踪事项')
        search.fill('合成未匹配查询')
        expect(rows).to_have_count(0)
        search.fill('')
        expect(rows).to_have_count(2)

    def test_receipt_undo_sends_the_server_returned_timestamp(self):
        self.seed('合成材料批次', kind='collections', targets=[self.a])
        self.office_home()
        chip = self.page.locator(f'[data-office-receive="{self.a}"]')

        def is_receipt(request):
            return request.method == 'POST' and request.url == self.url + '/api/office'

        with self.page.expect_request(is_receipt) as receive:
            chip.click()
        self.assertIsNone(receive.value.post_data_json['expected_received_at'])
        expect(chip).to_have_attribute('aria-pressed', 'true')
        expected = Office(self.store).read()['items'][0]['received'][self.a]
        with self.page.expect_request(is_receipt) as undo:
            self.page.locator('[data-office="undo-receipt"]').click()
        self.assertEqual(undo.value.post_data_json['expected_received_at'], expected)
        expect(chip).to_have_attribute('aria-pressed', 'false')
