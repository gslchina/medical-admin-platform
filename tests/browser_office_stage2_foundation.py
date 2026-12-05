"""Verify office search and the removal of receipt controls with a synthetic browser session."""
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
        item = dict(title=title, kind=kind, date=self.now,status='进行中', priority='中') | fields
        revision = office.read()['revision']
        if item.get('targets'):
            return office.change(dict(action='import', revision=revision,
                                      backup=dict(version=1, items=[dict(item,id='O-legacy-fixture')])))
        return office.change(dict(action='save', revision=revision,item=item))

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

    def test_legacy_receipt_controls_are_absent_and_notes_still_save(self):
        self.seed('合成材料批次', kind='collections', targets=[self.a])
        before = Office(self.store).read()['items'][0]
        self.office_home()
        row = self.page.locator('[data-office-item="O-legacy-fixture"]')
        expect(row.locator('[data-office-receive],[data-office-phone],[data-files-department]')).to_have_count(0)
        expect(self.page.locator('[data-office="undo-receipt"]')).to_have_count(0)
        row.locator('summary').click()
        row.locator('.office-note-form textarea').fill('合成推进备注')
        row.locator('.office-note-form button[type=submit]').click()
        expect(row.locator('.office-timeline')).to_contain_text('合成推进备注')
        after = Office(self.store).read()['items'][0]
        self.assertEqual((after['targets'],after['received']),(before['targets'],before['received']))
