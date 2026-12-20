"""Isolated staff training, attachment versioning and local reports."""
import unittest
import zipfile

from playwright.sync_api import expect
import browser_workflow


class TrainingBrowser(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof
    record = browser_workflow.WorkflowBrowser.record

    def open_training(self):
        self.page.locator('#nav a[href="#people/training"]').click()
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('业务培训')
        expect(self.page.locator('#page-title')).to_have_text('业务培训')
        expect(self.page.locator('.top-actions')).not_to_be_visible()
        expect(self.page.locator('#training-list')).to_be_visible()

    def action(self, name, area='#utility'):
        self.page.locator(f'{area} [data-tr="{name}"]').first.click()

    def field(self, name):
        return self.page.locator(f'#training-form [name="{name}"]')

    def save_form(self, preview=False):
        self.page.locator('#training-form button[type=submit]').click()
        if preview:
            expect(self.page.locator('#training-preview')).to_be_visible()
            self.page.locator('#training-confirm').click()
        expect(self.page.locator('#training-detail')).to_be_visible()

    def new(self,title):
        self.action('new','#actions')
        self.field('title').fill(title)
        self.field('department').select_option(self.b)

    def test_simple_create_attachments_summary_and_copy_next(self):
        self.open_training()
        self.new('上级通知 <b>合成</b>')
        self.field('first_count').fill('27')
        self.page.locator('#training-options').click()
        self.field('source').select_option('上级任务')
        self.field('subjects').fill('心肺复苏、除颤')
        self.field('materials').fill('通知')
        self.field('session_materials').fill('签到表')
        self.field('report_required').check()
        self.field('report_due').fill(self.now)
        self.save_form()
        detail = self.page.locator('#training-detail')
        expect(detail).to_contain_text('27 人次')
        expect(detail).to_contain_text('待报送')
        expect(detail).to_contain_text('签到表')
        expect(self.page.locator('#utility-title b')).to_have_count(0)
        self.action('files')
        for version in ('first','second'):
            self.field('slot').fill('通知')
            self.field('file').set_input_files(dict(name='通知.txt',mimeType='text/plain',buffer=version.encode()))
            self.page.locator('#training-form button[type=submit]').click()
            expect(self.page.locator('[data-training-file]')).to_have_count(1 if version=='first' else 2)
        with self.page.expect_download() as recorded:
            self.page.locator('[data-training-file] a[download]').first.click()
        self.assertEqual(recorded.value.path().read_bytes(),b'second')
        self.action('back')
        self.action('report')
        report = self.field('report')
        self.assertIn('27 人次',report.input_value())
        report.fill(report.input_value()+'\n经办人补充的合成说明')
        with self.page.expect_download() as word:
            self.action('word')
        with zipfile.ZipFile(word.value.path()) as archive:
            self.assertIn('经办人补充的合成说明',archive.read('word/document.xml').decode('utf-8'))
        self.save_form()
        self.action('report')
        self.assertIn('合成说明',self.field('report').input_value())
        self.action('back')
        self.action('copy')
        expect(self.field('title')).to_have_value('上级通知 <b>合成</b>')
        expect(self.field('first_count')).to_have_value('')
        self.field('title').fill('下期培训')
        self.save_form()
        expect(detail).to_contain_text('0 人次')
        expect(detail).to_contain_text('心肺复苏')
        expect(detail).not_to_contain_text('通知.txt')
        self.page.keyboard.press('Escape')
        self.action('period','#actions')
        self.action('generate')
        expect(self.page.locator('#training-period-text')).to_contain_text('27 人次')

    def test_roster_guest_score_retake_and_person_filter(self):
        self.save('people',dict(employee_no='0023',name='旁听甲',category='医生',department=self.a,
                                status='在职'),self.old)
        self.open_training()
        self.new('夏季急救')
        self.page.locator('#training-options').click()
        self.field('subjects').fill('除颤')
        self.save_form()
        self.action('roster')
        self.page.locator('#training-picker [data-person-id="'+self.person+'"]').check()
        self.save_form(preview=True)
        self.action('session')
        self.page.locator('#training-signin').click()
        self.action('select-visible')
        self.save_form(preview=True)
        detail = self.page.locator('#training-detail')
        expect(detail).to_contain_text('2 人次')
        expect(detail).to_contain_text('旁听 1')
        for grade,score in [('未合格','56'),('合格','91')]:
            self.action('assess')
            self.page.locator('#training-grades [data-result]').first.select_option(grade)
            self.page.locator('#training-grades [data-score]').first.fill(score)
            self.save_form(preview=True)
            expect(detail).to_contain_text('待补考 1' if grade=='未合格' else '完成 1')
        expect(detail).to_contain_text('1 场')
        self.action('assess')
        expect(self.page.locator('#training-attempts')).to_contain_text('56')
        expect(self.page.locator('#training-attempts')).to_contain_text('91')
        self.action('back')
        self.page.keyboard.press('Escape')
        self.page.locator('#training-person').fill('0001')
        expect(self.page.locator('#training-list')).to_contain_text('测试医生')
        self.page.locator('#training-person').fill('9999')
        expect(self.page.locator('#training-list')).not_to_contain_text('夏季急救')
        self.assertEqual(self.store.current(self.now)['activities'],{})

    def test_stale_form_cannot_overwrite_other_changes_or_leak_after_lock(self):
        self.open_training()
        self.new('正在编辑的培训草稿')
        self.field('first_count').fill('10')
        self.save('people',dict(self.record(),phone='其他操作的新值'),self.now,self.person)
        self.page.locator('#training-form button[type=submit]').click()
        expect(self.page.locator('#training-error')).to_contain_text('刷新')
        expect(self.field('title')).to_have_value('正在编辑的培训草稿')
        self.assertEqual(self.record()['phone'],'其他操作的新值')
        self.assertFalse(self.page.evaluate("async()=> (await (await fetch('/api/training')).json()).enabled"))
        self.assertFalse(self.page.evaluate("()=>[localStorage,sessionStorage].some(s=>JSON.stringify(s).includes('培训草稿'))"))
        self.page.once('dialog',lambda dialog:dialog.dismiss())
        self.page.keyboard.press('Escape')
        expect(self.field('title')).to_be_visible()
        self.page.once('dialog',lambda dialog:dialog.accept())
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#utility')).not_to_be_visible()
        expect(self.page.locator('#actions [data-tr=new]')).to_be_focused()
        self.page.reload()
        self.new('合成培训草稿')
        self.context.clear_cookies()
        self.page.evaluate("() => { api('/api/training').catch(() => {}); }")
        expect(self.page).to_have_url(self.url+'/locked')
        expect(self.page.locator('#password')).to_be_visible()
        expect(self.page.locator('#training-list')).to_have_count(0)
        expect(self.page.locator('#training-form')).to_have_count(0)

    def test_training_not_tied_to_medical_date_and_retired_participant_search(self):
        from medical_admin.office import Training
        service = Training(self.store)
        key = service.change(dict(action='task',revision=service.read()['revision'],
            entry=dict(title='业务学习',department=self.b,expected=[self.person]),
            first_session=dict(date=self.recent,people=[self.person])))['id']
        self.save('people',dict(self.record(),status='退休'),self.now,self.person)
        self.asof(self.old)
        self.open_training()
        loc = self.page.locator
        loc('#training-person').fill('0001')
        expect(loc('#training-list')).to_contain_text('退休')
        expect(loc('#training-list')).to_contain_text(self.recent)
        loc(f'#training-list [data-key="{key}"]').first.click()
        self.action('roster')
        expect(loc('[data-person-id="'+self.person+'"]')).to_be_checked()
        self.action('back')
        self.page.keyboard.press('Escape')
        loc('#nav a[href="#data/people"]').click()
        expect(loc('[data-personnel-tab=people]')).to_have_attribute('aria-pressed','true')
        expect(loc('#asof')).to_have_value(self.old)
        expect(loc('#list-table')).to_contain_text('在职')
        expect(loc('#list-table')).not_to_contain_text('退休')

    def test_planned_session_roster_review_and_retraining_keep_ids(self):
        self.open_training()
        self.new('补训核对')
        self.save_form()
        self.action('roster')
        self.action('select-visible')
        self.save_form(preview=True)
        self.action('review')
        self.field('review0').select_option('需补训')
        self.save_form(preview=True)
        expect(self.page.locator('#training-detail')).to_contain_text('待补训 1')
        self.action('session')
        self.field('date').fill('')
        self.field('planned').fill(self.now)
        self.field('makeup').check()
        self.save_form()
        expect(self.page.locator('#training-detail')).to_contain_text('0 场')
        self.action('edit-session')
        self.field('date').fill(self.now)
        self.page.locator('#training-signin').click()
        self.action('select-visible')
        self.save_form(preview=True)
        expect(self.page.locator('#training-detail')).to_contain_text('1 场 · 1 人次')
        expect(self.page.locator('#training-detail')).not_to_contain_text('待补训 1')

    def test_notice_reference_and_narrow_keyboard_path(self):
        from medical_admin.office import Office
        office = Office(self.store)
        item = office.change(dict(action='save',revision=office.read()['revision'],
            item=dict(kind='tasks',title='上级培训任务',date=self.now,status='进行中',priority='中',
                      responsible_dept_ids=[self.b])))['items'][0]
        source = office.change(dict(action='upload',id=item['id'],revision=office.read()['revision'],
                                    file='QQ==',name='培训原件.txt'))['files'][0]
        self.open_training()
        self.new('专项学习')
        self.page.locator('#training-options').click()
        self.field('notice_id').select_option(item['id'])
        self.save_form()
        loc = self.page.locator
        fold = loc('#training-detail summary').filter(has_text='关联事项')
        fold.focus()
        self.page.keyboard.press('Enter')
        expect(loc('#training-detail')).to_contain_text('配合科室')
        expect(loc('#training-detail a')).to_have_attribute('href','/api/office/file?id='+source['id']+'&view=1')
        for width in (1920,1440,1280,1024,720,512):
            self.page.set_viewport_size(dict(width=width,height=780))
            geometry = self.page.evaluate("""()=>{
                const content=document.querySelector('#utility-content');
                const drawer=document.querySelector('#utility').getBoundingClientRect();
                return [innerWidth-drawer.right, content.scrollWidth-content.clientWidth,
                        document.documentElement.scrollWidth-innerWidth];
            }""")
            self.assertEqual(geometry,[0,0,0],(width,geometry))
        self.page.keyboard.press('Escape')
        expect(loc('#utility')).not_to_be_visible()

    def test_department_summary_details_and_initialization_are_separate(self):
        loc = self.page.locator
        self.open_training()
        self.action('department','#actions')
        self.field('department').select_option(self.a)
        self.field('title').fill('科室业务学习')
        self.field('start').fill(self.now)
        self.field('end').fill(self.now)
        self.field('events').fill('4')
        self.field('visits').fill('86')
        self.save_form()
        self.action('session')
        self.field('count').fill('20')
        expect(self.field('coverage')).to_have_value('待核')
        self.field('coverage').select_option('已含')
        self.save_form()
        expect(loc('#training-detail')).to_contain_text('4 场')
        expect(loc('#training-detail')).to_contain_text('86 人次')
        self.action('edit-session')
        self.field('coverage').select_option('未含')
        self.save_form()
        expect(loc('#training-detail')).to_contain_text('5 场')
        expect(loc('#training-detail')).to_contain_text('106 人次')
        self.page.keyboard.press('Escape')
        loc('#training-department').select_option(self.b)
        expect(loc('#training-list tbody tr')).to_have_count(0)
        loc('#training-department').select_option(self.a)
        expect(loc('#training-list')).to_contain_text('科室业务学习')
