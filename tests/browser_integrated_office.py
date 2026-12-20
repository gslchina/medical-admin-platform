"""Walk the A3 routes using an ephemeral workstation."""
import unittest

from playwright.sync_api import expect
import browser_workflow as bw
from medical_admin.office import Training


class LinkedOffice(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save
    seed_beds = bw.WorkflowBrowser.seed_beds

    def follow(self, kind, key):
        p = self.page
        p.goto(self.url+'/#office')
        expect(p.locator('#office-list')).to_be_visible()
        p.locator('[data-office="new"]').click()
        form = p.locator('#office-form')
        form.locator('[name=title]').fill('合成复核')
        form.locator('[name=related_kind]').select_option(kind)
        field = form.locator('[name=related_key]')
        if kind=='consultations':
            field.fill(key)
        else:
            field.select_option(key)
        form.locator('[type=submit]').click()
        expect(p.locator('#utility')).not_to_be_visible()
        p.locator('#office-search').fill('复核')
        task = p.locator('.office-task')
        if not task.locator('details.office-task-detail').evaluate('e=>e.open'):
            task.locator('.office-task-detail > summary').click()
        task.locator('[name=note]').fill('只在内存中的草稿')
        task.locator('.office-checklist [name=text]').fill('未保存子项')
        task.locator('[data-office=related]').click()

    def returned(self):
        p = self.page
        expect(p.locator('#office-search')).to_have_value('复核')
        expect(p.locator('.office-task [name=note]')).to_have_value('只在内存中的草稿')
        expect(p.locator('.office-checklist [name=text]')).to_have_value('未保存子项')
        expect(p.locator('[data-office=related]')).to_be_focused()
        expect(p.locator('.office-task-detail')).to_have_attribute('open','')
        self.assertNotIn('只在内存',p.evaluate('JSON.stringify([localStorage,sessionStorage])'))

    def test_month_and_back_from_drawer(self):
        self.follow('consultations','2026-10')
        expect(self.page.locator('#utility-title')).to_have_text('2026-10 会诊月报')
        self.page.locator('#utility .return-office').click()
        self.returned()
        self.page.locator('#office-list [data-office-edit]').click()
        self.page.locator('#office-form [name=related_kind]').select_option('')
        self.page.locator('#office-form [type=submit]').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        expect(self.page.locator('[data-office=related]')).to_have_count(0)

    def test_exact_ward_and_browser_back(self):
        self.seed_beds()
        # The fixture wrote wards outside the page. Reload its dated snapshot.
        self.page.reload()
        self.follow('ward', self.w2)
        expect(self.page.locator('.ward-workspace')).to_be_visible()
        self.assertEqual(self.page.evaluate('wardWorkspace.ward'), self.w2)
        expect(self.page.locator('#actions [data-new]')).to_have_count(0)
        self.page.go_back()
        self.returned()

    def test_retake_and_lock(self):
        t = Training(self.store)
        def change(action, **fields):
            return t.change(dict(action=action, revision=t.read()['revision'], **fields))
        key = change('task',entry=dict(title='合成培训',department=self.a,
                     subjects=['项目甲','项目乙'],expected=[self.person]))['id']
        change('session',id=key,entry=dict(date=self.now,people=[self.person]))
        change('assess',id=key,attempts=[dict(subject='项目甲',person=self.person,
                                        date=self.now,result='未合格',score='55')])
        self.follow('training', key)
        expect(self.page.locator('#training-grades .training-grade:visible')).to_have_count(1)
        expect(self.page.locator('#training-grades .training-grade:visible')).to_contain_text('项目甲')
        self.page.locator('#utility .return-office').click()
        self.returned()
        self.page.evaluate('lockWorkstation()')
        expect(self.page.locator('[data-office=related]')).to_have_count(0)
        self.assertNotIn('只在内存',self.page.evaluate('document.body.innerText'))
