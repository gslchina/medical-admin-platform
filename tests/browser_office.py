"""Unified office ledger, synthetic records and isolated SQLite only."""
import hashlib
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from browser_workflow import WorkflowBrowser
from medical_admin.attachments import Attachments
from medical_admin.migrations import migrate_office_workflow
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
 def rows(self):
  return self.page.locator('#office-list .office-task')
 def prepare_workflow(self):
  revision = Office(self.store).read()['revision']
  migrate_office_workflow(self.store, revision)
  self.page.reload()
  expect(self.page.locator('#office-calendar')).to_be_visible()
 def open_new(self, title, *, internal=False, collection=False):
  self.page.locator('#actions [data-office="new"]').click()
  form = self.page.locator('#office-form')
  form.locator('[name="title"]').fill(title)
  form.locator('[name="internal"]').set_checked(internal)
  form.locator('[name="collection"]').set_checked(collection)
  return form

 def test_receipt_undo_phone_timeline_and_calendar(self):
  self.seed()
  expect(self.page.locator('.office-tabs button')).to_have_text(['工作台账', '完整日程历', '工作汇总与简报'])
  collection = self.rows().filter(has_text='收集科室工作反馈')
  chip = collection.locator(f'[data-office-receive="{self.a}"]')
  chip.click()
  expect(chip).to_have_attribute('aria-pressed', 'true')
  self.page.locator('[data-office="undo-receipt"]').click()
  expect(chip).to_have_attribute('aria-pressed', 'false')
  collection.locator(f'[data-office-phone="{self.a}"]').click()
  expect(self.page.locator('#utility')).to_contain_text('6322')
  self.page.locator('#utility [data-close]').click()
  expect(chip).to_have_attribute('aria-pressed', 'false')

  task = self.rows().filter(has_text='核对临床工作计划')
  task.locator('summary').click()
  task.locator('textarea').fill('已电话沟通，等待反馈')
  task.locator('.office-note-form button[type=submit]').click()
  expect(task.locator('.office-timeline')).to_contain_text('已电话沟通，等待反馈')
  day = self.page.locator(f'[data-office-day="{self.now}"]')
  expect(day.locator('.task-dot')).to_have_count(1)
  expect(day.locator('.collection-dot')).to_have_count(1)
  day.click()
  expect(self.page.locator('.office-agenda')).to_contain_text('收集科室工作反馈')
  expect(self.page.locator('.office-agenda')).to_contain_text('医疗质量协调会')
  self.page.locator('[data-office="recent"]').click()
  self.page.locator('#office-owner').select_option('合成经办乙')
  expect(self.rows()).to_have_count(1)
  self.page.reload()
  expect(self.page.locator('#office-calendar')).to_be_visible()
  expect(self.rows()).to_have_count(4)

 def test_inline_attachment_draft_survives_receipt_redraw(self):
  self.seed()
  collection = self.rows().filter(has_text='收集科室工作反馈')
  collection.locator('summary').click()
  form = collection.locator('.office-inline-upload')
  selected_files = form.locator('[name="files"]')
  selected_files.set_input_files(dict(name='draft.txt', mimeType='text/plain', buffer=b'draft'))
  form.locator('[data-inline-file-date]').fill(self.old)
  form.locator('[data-inline-file-note]').fill('保留合成版本备注')
  chip = collection.locator(f'[data-office-receive="{self.a}"]')
  chip.click()
  expect(chip).to_have_attribute('aria-pressed', 'true')
  expect(form.locator('[data-inline-file-note]')).to_have_value('保留合成版本备注', timeout=2000)
  expect(form.locator('[data-inline-file-date]')).to_have_value(self.old)
  self.assertEqual(selected_files.evaluate('(input)=>input.files[0].name'), 'draft.txt')
  selected_files.set_input_files([])

 def test_office_uses_today_after_viewing_medical_history(self):
  date_input = self.page.locator('#asof')
  date_input.fill(self.old)
  date_input.dispatch_event('change')
  expect(self.page.locator('#footer-date')).to_have_text('数据日期 ' + self.old)
  self.page.locator('#nav a[href="#office"]').click()
  expect(self.page.locator('#office-calendar')).to_be_visible()
  expect(self.page.locator('#page-subtitle')).to_have_text('当前办公台账 · 今天 ' + self.now, timeout=2000)
  expect(date_input).to_be_hidden()
  expect(self.page.locator('#historical')).to_be_hidden()
  self.page.locator('#nav a[href="#dashboard"]').click()
  expect(date_input).to_be_visible()
  expect(date_input).to_have_value(self.old)

 def test_receipt_undo_cannot_revert_a_concurrent_receipt(self):
  self.seed()
  collection = self.rows().filter(has_text='收集科室工作反馈')
  item_id = collection.get_attribute('data-office-item')
  chip = collection.locator(f'[data-office-receive="{self.a}"]')
  ledger = Office(self.store)
  intervening_revisions = []

  def change_before_refresh(route):
   if not intervening_revisions:
    view = ledger.read()
    [item] = [item for item in view['items'] if item['id'] == item_id]
    received_at = item['received'][self.a]
    changed = ledger.change(dict(action='receive', id=item_id, department=self.a,
                                 expected_received_at=received_at, revision=view['revision']))
    intervening_revisions.append(changed['revision'])
   route.continue_()

  self.page.route('**/api/office/work-items', change_before_refresh)
  chip.click()
  undo = self.page.locator('[data-office="undo-receipt"]')
  expect(undo).to_be_visible()
  expect(chip).to_have_attribute('aria-pressed', 'false')
  with self.page.expect_response(lambda response: response.url == self.url + '/api/office'
                                 and response.request.method == 'POST') as attempted:
   undo.click()
  self.assertEqual(attempted.value.status, 409)
  view = ledger.read()
  self.assertEqual([view['revision']], intervening_revisions)
  [item] = [item for item in view['items'] if item['id'] == item_id]
  self.assertNotIn(self.a, item['received'])

 def test_create_internal_collection_and_combined_items(self):
  self.seed()
  self.prepare_workflow()
  expect(self.page.locator('[data-office="new"]')).to_have_count(1)
  expect(self.page.locator('[data-office-create]')).to_have_count(0)
  cases = (
   ('合成科内落实', True, False, '合成经办甲', '合成配合部门', []),
   ('合成多科落实', False, True, '', '', [self.a, self.b]),
   ('合成一事项组合落实', True, True, '合成经办乙', '合成组合配合', [self.a, self.b]),
  )
  ledger = Office(self.store)
  for index, (title, internal, collection, owner, department, targets) in enumerate(cases, 1):
   with self.subTest(title=title):
    form = self.open_new(title, internal=internal, collection=collection)
    expect(form.locator('select[name=kind]')).to_have_count(0)
    if internal:
     form.locator('[name="owner"]').fill(owner)
     form.locator('[name="dept"]').fill(department)
    for target in targets:
     form.locator(f'[name="targets"][value="{target}"]').check()
    self.submit()
    row = self.rows().filter(has_text=title)
    expect(row).to_have_count(1)
    expect(row.locator('[data-office-receive]')).to_have_count(len(targets))
    items = ledger.read()['items']
    self.assertEqual(len(items), 4 + index)
    [item] = [item for item in items if item['title'] == title]
    self.assertEqual((item['owner'], item['dept'], item['date']), (owner, department, self.now))
    self.assertCountEqual(item['targets'], targets)
    self.assertFalse(item['parent'])

 def test_new_item_preserves_individual_same_name_attachment_versions(self):
  self.seed()
  self.prepare_workflow()
  title = '合成多文件归档'
  form = self.open_new(title, internal=True)
  form.locator('[name="owner"]').fill('合成经办甲')
  filename = '合成同名依据.txt'
  contents = (b'synthetic original version', b'synthetic revised version')
  reports = (self.old, self.now)
  notes = ('合成初版备注', '合成修订备注')
  form.locator('#office-new-files').set_input_files([
   dict(name=filename, mimeType='text/plain', buffer=body) for body in contents
  ])
  for index, (reported, note) in enumerate(zip(reports, notes)):
   form.locator('[data-new-file-date]').nth(index).fill(reported)
   form.locator('[data-new-file-note]').nth(index).fill(note)
  self.submit()
  row = self.rows().filter(has_text=title)
  expect(row.locator('summary')).to_contain_text('📎 2')
  state = Office(self.store).read()
  [item] = [item for item in state['items'] if item['title'] == title]
  files = [file for file in state['files'] if file['item'] == item['id']]
  self.assertEqual(len({file['id'] for file in files}), 2)
  by_note = {file['note']: file for file in files}
  for reported, note, content in zip(reports, notes, contents):
   file = by_note[note]
   self.assertEqual((file['name'], file['reported'], file['department']), (filename, reported, ''))
   self.assertEqual(Attachments(self.store).get(file['id'])['content'], content)
   self.assertEqual(file['sha256'], hashlib.sha256(content).hexdigest())

 def test_invalid_attachment_preserves_successes_on_both_sides(self):
  self.seed()
  self.prepare_workflow()
  title = '合成部分归档'
  form = self.open_new(title, internal=True)
  form.locator('[name="owner"]').fill('合成经办甲')
  form.locator('#office-new-files').set_input_files([
   dict(name='first.txt', mimeType='text/plain', buffer=b'first'),
   dict(name='invalid.pdf', mimeType='application/pdf', buffer=b'not a PDF'),
   dict(name='last.txt', mimeType='text/plain', buffer=b'last'),
  ])
  form.locator('button[type=submit]').click()
  expect(form.locator('#office-error')).to_contain_text('invalid.pdf')
  expect(form.locator('#office-error')).to_contain_text('已归档 2 份')
  self.assertEqual(form.locator('#office-new-files').evaluate('(input)=>Array.from(input.files, f=>f.name)'),
                   ['invalid.pdf'])
  view = Office(self.store).read()
  [item] = [item for item in view['items'] if item['title'] == title]
  files = [file for file in view['files'] if file['item'] == item['id']]
  self.assertCountEqual([file['name'] for file in files], ['first.txt', 'last.txt'])
  expect(self.rows().filter(has_text=title).locator('summary')).to_contain_text('📎 2')

 def test_legacy_types_and_status_changes_remain_operable(self):
  self.seed()
  ledger = Office(self.store)
  for kind, title in (('docs', '合成历史会议纪要'), ('records', '合成历史指标记录'), ('collab', '合成历史协同')):
   ledger.change(dict(action='save', revision=ledger.read()['revision'], item=dict(
    kind=kind, title=title, date=self.now, status='待处理', priority='中',
    content='合成历史原文', **({'value': '1', 'metric': '合成指标', 'dept': '内科'} if kind == 'records' else {}))))
  self.page.reload()
  expect(self.rows()).to_have_count(7)
  record = self.rows().filter(has_text='合成历史指标记录')
  record.locator('summary').click()
  record.locator('[data-office-edit]').click()
  form = self.page.locator('#office-form')
  expect(form.locator('[name="status"]')).to_be_visible(timeout=2000)
  form.locator('[name="status"]').select_option('待反馈')
  form.locator('[name="priority"]').select_option('高')
  form.locator('[name="metric"]').fill('合成修订指标')
  form.locator('[name="value"]').fill('1.25')
  form.locator('[name="unit"]').fill('份')
  self.submit()
  saved = [item for item in ledger.read()['items'] if item['title'] == '合成历史指标记录']
  self.assertEqual([(item['status'], item['priority'], item['metric'], item['value'], item['unit'],
                     item['department'], item['dept']) for item in saved],
                   [('待反馈', '高', '合成修订指标', '1.25', '份', '', '内科')])
  document = self.rows().filter(has_text='合成历史会议纪要')
  expect(document).to_have_count(1)
  document.locator('summary').click()
  expect(document.locator('.office-content')).to_have_text('合成历史原文')
  document.locator('[data-office-toggle]').click()
  expect(self.rows()).to_have_count(6)
  expect(self.page.locator('.office-kpi').nth(3).locator('strong')).to_have_text('1项')
  self.page.locator('[data-office-status="done"]').click()
  expect(self.rows()).to_have_count(1)
  expect(document).to_be_visible()
  self.page.locator('[data-office-status="all"]').click()
  expect(self.rows()).to_have_count(7)
  self.page.locator('[data-office-status="active"]').click()
  expect(self.rows()).to_have_count(6)

 def test_responsive_screenshots_and_save_freeze(self):
  self.seed();out=Path(__file__).resolve().parents[1]/'docs/reviews/office-followup-20261116';out.mkdir(parents=True,exist_ok=True)
  self.prepare_workflow()
  for tab in ['home','calendar']:
   self.page.locator(f'[data-office-tab="{tab}"]').click();expect(self.page.locator('#office-calendar')).to_be_visible()
   for width in [1920,1440,1280,1024,768,390]:
    self.page.set_viewport_size(dict(width=width,height=1000));self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(tab,width))
    if width in [1440,390]:self.page.screenshot(path=str(out/f'{tab}-{width}.png'),full_page=True)
  self.open_new('保存保护验证', internal=True).locator('[name="owner"]').fill('合成经办甲');checks=[]
  def hold(route):
   if route.request.method=='POST':checks.append(self.page.locator('#office-form [name=title]').is_disabled())
   route.continue_()
  self.page.route('**/api/office',hold);self.submit();self.assertEqual(checks,[True])

if __name__=='__main__':unittest.main(defaultTest='OfficeBrowser')
