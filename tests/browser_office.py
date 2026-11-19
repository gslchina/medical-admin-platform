"""Daily follow-up workstation, synthetic records and isolated SQLite only."""
import sys,unittest
from pathlib import Path
from datetime import date,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parent))
from browser_workflow import WorkflowBrowser
from medical_admin.office import Office
from playwright.sync_api import expect

class OfficeBrowser(unittest.TestCase):
 setUpClass=classmethod(WorkflowBrowser.setUpClass.__func__)
 tearDownClass=classmethod(WorkflowBrowser.tearDownClass.__func__)
 setUp=WorkflowBrowser.setUp
 tearDown=WorkflowBrowser.tearDown
 save=WorkflowBrowser.save
 def seed(self):
  self.save('contacts',dict(name='合成内科值班室',kind='公用',department=self.a,short_phone='6322',status='启用'),self.old)
  ledger=Office(self.store)
  for kind,title,extra in [('tasks','整理月度医疗质量分析材料',{}),('tasks','核对临床工作计划',{'owner':'合成经办乙','priority':'高'}),('collections','收集科室工作反馈',{'targets':[self.a,self.b]}),('meetings','医疗质量协调会',{})]:
   item=dict(kind=kind,title=title,date=self.now,status='进行中',priority='中',owner='合成经办甲',content='合成资料，仅用于验收',department=self.a,**{})
   item.update(extra);ledger.change(dict(action='save',item=item,revision=ledger.read()['revision']))
  self.page.reload();self.page.locator('#nav a[href="#office"]').click();expect(self.page.locator('#office-calendar')).to_be_visible()
 def submit(self):
  self.page.locator('#office-form button[type=submit]').click();expect(self.page.locator('#utility')).not_to_be_visible()
 def test_receipt_undo_phone_timeline_and_calendar(self):
  self.seed();expect(self.page.locator('.office-tabs button')).to_have_count(3)
  chip=self.page.locator(f'[data-office-receive="{self.a}"]');chip.click();expect(self.page.locator(f'[data-office-receive="{self.a}"]')).to_have_attribute('aria-pressed','true')
  self.page.locator('[data-office="undo-receipt"]').click();expect(self.page.locator(f'[data-office-receive="{self.a}"]')).to_have_attribute('aria-pressed','false')
  self.page.locator(f'[data-office-phone="{self.a}"]').click();expect(self.page.locator('#utility')).to_contain_text('6322');self.page.locator('#utility [data-close]').click()
  detail=self.page.locator('.office-task').first;detail.locator('summary').click();detail.locator('textarea').fill('已电话沟通，等待反馈');detail.locator('button[type=submit]').click()
  expect(self.page.locator('.office-task[open] .office-timeline')).to_contain_text('已电话沟通，等待反馈')
  day=self.page.locator(f'[data-office-day="{self.now}"]');expect(day.locator('.task-dot')).to_have_count(1);expect(day.locator('.collection-dot')).to_have_count(1);day.click()
  expect(self.page.locator('.office-agenda')).to_contain_text('收集科室工作反馈');expect(self.page.locator('.office-agenda')).to_contain_text('医疗质量协调会')
  self.page.locator('#office-owner').select_option('合成经办乙');expect(self.page.locator('.office-task')).to_have_count(1)
  self.page.reload();expect(self.page.locator('#office-calendar')).to_be_visible();expect(self.page.locator('.office-task')).to_have_count(2)
 def test_edit_targets_complete_templates_and_legacy(self):
  self.seed();self.page.locator('[data-office-create=collections]').click();self.page.locator('#office-form [name=title]').fill('合成新增催收专项');self.page.locator(f'#office-form [name=targets][value="{self.a}"]').check();self.submit()
  self.page.locator('[data-office="library"]').click();self.page.locator('[data-office-template="1"]').click();expect(self.page.locator('#office-form textarea')).to_contain_text('会议纪要');self.submit()
  self.page.locator('[data-office="library"]').click();self.page.locator('#office-library-search').fill('会议纪要');expect(self.page.locator('#office-library-list')).to_contain_text('会议纪要');self.page.locator('#utility [data-close]').click()
  self.page.locator('.office-task').first.locator('summary').click();self.page.locator('[data-office-toggle]').first.click();expect(self.page.locator('.office-task')).to_have_count(1)
  expect(self.page.locator('.office-kpi').nth(3).locator('strong')).to_contain_text('1')
 def test_responsive_screenshots_and_save_freeze(self):
  self.seed();out=Path(__file__).resolve().parents[1]/'docs/reviews/office-followup-20261116';out.mkdir(parents=True,exist_ok=True)
  for tab in ['home','collections','calendar']:
   self.page.locator(f'[data-office-tab="{tab}"]').click();expect(self.page.locator('#office-calendar')).to_be_visible()
   for width in [1920,1440,1024,768,390]:
    self.page.set_viewport_size(dict(width=width,height=1000));self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(tab,width))
    if width in [1440,390]:self.page.screenshot(path=str(out/f'{tab}-{width}.png'),full_page=True)
  self.page.locator('#actions [data-office=new]').click();self.page.locator('#office-form [name=title]').fill('保存保护验证');checks=[]
  def hold(route):
   if route.request.method=='POST':checks.append(self.page.locator('#office-form [name=title]').is_disabled())
   route.continue_()
  self.page.route('**/api/office',hold);self.submit();self.assertEqual(checks,[True])

if __name__=='__main__':unittest.main(defaultTest='OfficeBrowser')
