"""Real offline medical technology flows in a disposable service."""
import unittest

from playwright.sync_api import expect

import browser_workflow as bw
from medical_admin.technology import Technology


class TechnologyBrowser(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def start(self):
        self.page.locator('#nav [href="#technology"]').click()
        expect(self.page.locator('#technology-workspace .mt-metrics')).to_be_visible()
        expect(self.page.locator('#nav [aria-current]')).to_have_text('医疗技术管理')
        expect(self.page.locator('.top-actions')).not_to_be_visible()

    def fill(self, **values):
        for key, value in values.items():
            node = self.page.locator(f'#mt-form [name="{key}"]')
            if node.evaluate('n=>n.tagName')=='SELECT':
                node.select_option(value)
            else:
                node.fill(value)

    def submit(self):
        self.page.locator('#mt-submit').click()
        expect(self.page.locator('#mt-preview')).to_be_visible()
        self.page.locator('#mt-submit').click()
        expect(self.page.locator('#utility')).to_be_hidden()
        expect(self.page.locator('#technology-workspace[aria-busy]')).to_have_count(0)

    def command(self, name, root='#technology-workspace'):
        self.page.locator(root+f' [data-mt="{name}"]').first.click()

    def test_register_review_update_and_drill_from_annual(self):
        self.start()
        self.command('new-catalog','#actions')
        self.fill(code='001', name='流程核对 <合成甲>')
        self.submit()
        expect(self.page.locator('.mt-table')).to_contain_text('流程核对 <合成甲>')
        self.command('view-catalog')
        self.command('for-project','#utility')
        self.fill(department=self.a,owner=self.person,applied='2026-01-01',technical='通过',technical_on='2026-02-10')
        self.submit()
        expect(self.page.locator('.mt-table')).to_contain_text('伦理审查')
        self.command('view-project')
        self.command('edit-project','#utility')
        self.fill(ethics='通过',ethics_on='2026-02-25',admission='准入',admitted='2026-02-26',
                  first='2026-03-01',filing='已备案',filed='2026-03-02',status='开展中',reference='合成文号',due='2027-01-01')
        self.submit()
        self.command('view-project')
        expect(self.page.locator('#utility')).to_contain_text('历次登记（2）')
        self.command('for-evaluation','#utility')
        self.fill(date='2026-04-05',result='待复核',due='2027-06-01')
        self.submit()
        self.page.locator('[data-mt=tab][data-key=annual]').click()
        self.page.locator('#mt-year').fill('2026')
        self.page.locator('#mt-year').press('Tab')
        expect(self.page.locator('[data-mt=annual][data-key=evaluations]')).to_have_text('1')
        self.page.locator('[data-mt=annual][data-key=evaluations]').click()
        expect(self.page.locator('.mt-table tbody tr')).to_have_count(1)
        expect(self.page.locator('.mt-table')).to_contain_text('待复核')
        self.page.get_by_role('button',name='返回年度汇总').click()
        with self.page.expect_download() as download:
            self.command('export')
        text = download.value.path().read_text(encoding='utf-8-sig')
        self.assertIn('2026',text)
        self.assertIn('跟踪评价',text)
        self.assertNotIn('流程核对',text)

    def seed(self):
        tech = Technology(self.store)
        def save(action, **entry):
            return tech.change(dict(revision=tech.read()['revision'],action=action,entry=entry))['id']
        key = save('catalog',code='0001',category='分级手术',name='合成分级项目')
        for i,d in enumerate((self.a, self.b)):
            project = save('project',technology=key,department=d,owner=self.person,applied='2026-01-01')
            if not i:
                save('authorization',project=project,person=self.person,effective='2026-02-02',
                     scope='合成操作',grade='二级')

    def test_project_details_use_the_same_next_evaluation_as_the_ledger(self):
        tech = Technology(self.store)

        def add(action, **entry):
            return tech.change(dict(action=action, entry=entry, revision=tech.read()['revision']))['id']

        scheduled = '2027-01-01'
        cases = (
            ('项目原计划', [], scheduled),
            ('跟踪后变更', [('2026-03-01', '2027-04-01'), ('2026-04-01', '2027-06-01')], '2027-06-01'),
            ('评价未填日期', [('2026-04-01', '')], '—'),
            ('未来评价', [('2099-01-01', '2099-07-01')], scheduled),
        )
        for index, (name, reviews, _) in enumerate(cases):
            catalog = add('catalog', code=f'T{index}', name=name)
            project = add('project', technology=catalog, department=self.a, owner=self.person,
                          applied='2026-01-01', due=scheduled)
            for when, due in reviews:
                add('evaluation', project=project, date=when, due=due)

        self.start()
        panel = self.page.locator('#utility')
        details = panel.locator('.mt-details').first
        for name, _, expected in cases:
            with self.subTest(project=name):
                row = self.page.locator('.mt-table tbody tr').filter(has_text=name)
                expect(row.locator('td').nth(5)).to_have_text(expected)
                row.locator('[data-mt=view-project]').click()
                try:
                    expect(details.locator('dt:text-is("下次评价日期") + dd')).to_have_text(expected)
                    if expected != scheduled:
                        expect(details.locator('dt:text-is("项目预定评价日") + dd')).to_have_text(scheduled)
                finally:
                    panel.locator('[data-close=utility]').first.click()
                    expect(panel).to_be_hidden()

    def test_authorization_history_filters_and_small_viewports(self):
        self.seed()
        self.start()
        p = self.page
        for width in (1920,1440,1280,1024,640,512):
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width,height=800))
                self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=window.innerWidth'))
                if width>=1024:
                    self.assertTrue(p.locator('#nav [aria-current]').evaluate("""link=>{
                      const title=[...link.childNodes].find(n=>n.nodeType===3&&n.textContent.trim());
                      const range=document.createRange();range.selectNodeContents(title);
                      return range.getClientRects().length===1&&link.scrollWidth<=link.clientWidth;
                    }"""))
                expect(p.locator('[data-mt=metric] strong')).to_have_text(['2','1','2','1'])
                expect(p.locator('#mt-content tbody tr')).to_have_count(2)
        p.set_viewport_size(dict(width=1024,height=768))
        p.locator('#mt-department').select_option(self.a)
        expect(p.locator('tbody tr')).to_have_count(1)
        p.locator('#mt-query').fill('没有此项')
        expect(p.locator('#mt-content')).to_contain_text('没有匹配的记录')
        p.locator('[data-mt=metric][data-key=active]').click()
        expect(p.locator('.mt-table')).to_contain_text('二级')
        self.command('view-authorization')
        self.command('renew','#utility')
        self.fill(effective='2026-10-01',decision='终止')
        self.submit()
        expect(p.locator('.mt-table tbody tr')).to_have_count(2)
        expect(p.locator('[data-mt=metric][data-key=active] strong')).to_have_text('0')
        p.locator('#mt-on').fill('2026-09-30')
        p.locator('#mt-on').press('Tab')
        expect(p.locator('[data-mt=metric][data-key=active] strong')).to_have_text('1')
        self.command('view-authorization')
        expect(p.locator('#utility')).to_contain_text('本项目授权历史')
        expect(p.locator('dialog[open]')).to_have_count(1)

    def test_review_invalidated_revision_conflict_and_lock(self):
        self.start()
        self.command('new-catalog','#actions')
        self.fill(code='001', name='第一版')
        self.page.locator('#mt-submit').click()
        self.fill(name='变更名称')
        expect(self.page.locator('#mt-preview')).to_be_hidden()
        self.save('departments',dict(name='并发合成科室',category='临床',status='启用'),self.old)
        self.page.locator('#mt-submit').click()
        self.page.locator('#mt-submit').click()
        expect(self.page.locator('#mt-error')).to_contain_text('已变化')
        self.page.evaluate('lockWorkstation()')
        expect(self.page.locator('#mt-form')).to_have_count(0)
        expect(self.page.locator('body')).not_to_contain_text('变更名称')
        self.assertEqual(Technology(self.store).read()['catalog'],[])
