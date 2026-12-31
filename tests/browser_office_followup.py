import unittest

from playwright.sync_api import expect
import browser_workflow
from medical_admin.office import Office


from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree
from medical_admin.migrations import migrate_office_workflow


class DailyOffice(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof

    def go(self, route):
        self.page.evaluate('route => location.hash=route', route)

    def start(self):
        self.go('office')
        expect(self.page.locator('#office-list')).to_be_visible()

    def test_deadline_free_item_has_followup_not_overdue_and_assignable_child(self):
        dept = self.save('departments',dict(name='医务科',status='启用',category='职能'),self.old)
        staff = [self.save('people',dict(employee_no=no,name='同名经办人',category='医生',status='在职',
                       department=dept),self.old) for no in ('0100','0101')]
        self.start()
        self.page.locator('[data-office="new"]').click()
        form = self.page.locator('#office-form')
        form.locator('[name=title]').fill('合成事项 <甲>')
        self.assertFalse(form.locator('[name=date]').evaluate('el=>el.required'))
        form.locator('[name=date]').fill('')
        form.locator('[name=follow_up]').fill(self.now)
        form.locator('[name=tags]').fill('院务，培训,院务')
        form.locator('[name=important]').check()
        form.locator('.office-team summary').click()
        for value in staff:
            form.locator(f'[name=owner_ids][value="{value}"]').check()
        for value in (self.a,self.b):
            form.locator(f'[name=responsible_dept_ids][value="{value}"]').check()
        form.locator('[type=submit]').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        task = self.page.locator('.office-task')
        expect(task.locator('summary')).to_contain_text('无截止日')
        expect(task.locator('summary')).to_contain_text('重点')
        expect(self.page.locator('[data-office-kpi=overdue] strong')).to_contain_text('0')
        expect(self.page.locator('.office-agenda')).to_contain_text('跟进')
        expect(self.page.locator('#office-extra')).to_be_hidden()
        self.page.locator('#office-more').press('Enter')
        self.page.locator('#office-tag').select_option('培训')
        self.page.locator('#office-owner').select_option('person:'+staff[1])
        self.page.locator('#office-department').select_option(self.b)
        expect(task).to_have_count(1)
        task.locator('.office-task-detail > summary').click()
        child = task.locator('.office-checklist')
        child.locator('[name=text]').fill('联系医院')
        child.get_by_role('button',name='分工与跟进').click()
        child.locator('[name=owner_id]').select_option(staff[0])
        child.locator('[name=department]').select_option(self.a)
        child.locator('[name=follow_up]').fill(self.old)
        child.get_by_role('button',name='添加子项').click()
        expect(child.locator('li')).to_contain_text('0100')
        expect(child.locator('li')).to_contain_text(self.old)
        expect(self.page.locator('#office-calendar')).to_contain_text('待跟进')
        child.locator('li input[type=checkbox]').check()
        expect(self.page.locator('#office-calendar')).not_to_contain_text('待跟进')
        task.locator('[data-office-toggle]').click()
        expect(task).to_have_count(0)
        expect(self.page.locator('.office-agenda')).not_to_contain_text('跟进')
        row = Office(self.store).read()['items'][0]
        self.assertEqual(row['tags'], ['院务','培训'])
        self.assertEqual(set(row['owner_ids']),set(staff))

    def test_memo_convert_keeps_original_and_attachment_and_is_not_counted_twice(self):
        self.start()
        expect(self.page.locator('[data-office="memo-new"]')).to_be_hidden()
        self.page.locator('[data-office-status=memos]').click()
        self.page.locator('[data-office="memo-new"]').click(timeout=1400)
        form = self.page.locator('#office-form')
        form.locator('[name=title]').fill('交班记录')
        form.locator('[name=content]').fill('原文 & <标题>')
        form.locator('[name=tags]').fill('交班')
        form.locator('#office-new-files').set_input_files(dict(name='依据.txt',mimeType='text/plain',buffer=b'note'))
        form.locator('[type=submit]').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        memo = self.page.locator('.office-task')
        expect(memo).to_contain_text('交班记录')
        expect(self.page.locator('[data-office-kpi=pending] strong')).to_contain_text('0')
        before = Office(self.store).read()
        memo.locator('.office-task-detail > summary').click()
        memo.get_by_role('button', name='转为工作事项').click()
        form.locator('[name=title]').fill('整理交班表')
        form.locator('[name=date]').fill('')
        form.locator('[type=submit]').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        expect(memo.locator('.office-task-detail > summary')).to_contain_text('整理交班表')
        if not memo.locator('details.office-task-detail').evaluate('el=>el.open'):
            memo.locator('.office-task-detail > summary').click()
        expect(memo).to_contain_text('交班记录')
        expect(memo).to_contain_text('依据.txt')
        expect(self.page.locator('[data-office-kpi=pending] strong')).to_contain_text('1')
        self.page.locator('[data-office-status=memos]').click()
        expect(memo).to_have_count(0)
        after = Office(self.store).read()
        self.assertEqual([r['id'] for r in before['items']], [r['id'] for r in after['items']])
        self.assertEqual(before['files'], after['files'])

    def test_five_hundred_folded_rows_have_no_forms_and_restore_pending_text_and_files(self):
        import json
        with self.store.connect() as c:
            c.execute('CREATE TABLE office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            c.executemany('INSERT INTO office_items VALUES(?,?)', [(str(i),json.dumps(dict(
                id=str(i),kind='tasks',title=f'合成事项{i}',status='待处理',priority='中',date=self.now,
                notes=[dict(text='目标历史备注' if i==0 else '合成备注',at=self.now+'T10:00:00+08:00')])))
                for i in range(500)])
        self.start()
        expect(self.page.locator('.office-task')).to_have_count(500)
        self.assertEqual(self.page.locator('#office-list form').count(),0)
        task = self.page.locator('[data-office-item="0"]')
        summary=task.locator('.office-task-detail > summary')
        summary.click()
        task.locator('textarea').fill('草稿未提交')
        task.locator('.office-note-form [name=highlight]').check()
        task.locator('.office-checklist [name=text]').fill('待办草稿')
        file=task.locator('.office-inline-upload input[type=file]')
        file.set_input_files(dict(name='未传.txt',mimeType='text/plain',buffer=b'retry'))
        summary.click()
        expect(self.page.locator('#office-list form')).to_have_count(0)
        self.page.locator('#office-search').fill('目标历史备注')
        expect(self.page.locator('.office-task')).to_have_count(1)
        summary.click()
        expect(task.locator('textarea')).to_have_value('草稿未提交')
        expect(task.locator('.office-note-form [name=highlight]')).to_be_checked()
        expect(task.locator('.office-checklist [name=text]')).to_have_value('待办草稿')
        self.assertEqual(file.evaluate('el=>el.files[0].name'), '未传.txt')

    def test_upload_same_filename_on_two_notes_and_keep_stable_versions(self):
        self.start()
        self.page.locator('[data-office=new]').click()
        form=self.page.locator('#office-form')
        form.locator('[name=title]').fill('合成进展附件')
        form.locator('[type=submit]').click()
        task=self.page.locator('.office-task')
        task.locator('.office-task-detail > summary').click()
        for index in (0,1):
            note=task.locator('.office-note-form')
            note.locator('textarea').fill('收到资料 '+str(index))
            note.locator('[type=submit]').click()
            expect(task.locator('.office-timeline li')).to_have_count(index+1)
            expect(task.locator('.office-timeline')).to_contain_text('收到资料 '+str(index))
            upload=task.locator('.office-inline-upload')
            upload.locator('input[type=file]').set_input_files(dict(
                name='同名.txt',mimeType='text/plain',buffer=('v'+str(index)).encode('utf-8')))
            upload.locator('[data-inline-note-index]').select_option(str(index),timeout=1500)
            upload.locator('[type=submit]').click()
            link=task.locator('.office-timeline li').nth(index).get_by_role('link',name='同名.txt')
            expect(link).to_be_visible()
            self.assertEqual(self.page.request.get(self.url+link.get_attribute('href')).text(),'v'+str(index))
        expect(task.locator('.office-inline-file')).to_have_count(2)
        expect(task.locator('.office-timeline a')).to_have_count(2)

    def test_brief_reopens_with_original_filters_materials_and_export_period(self):
        office=Office(self.store)
        migrate_office_workflow(self.store,office.read()['revision'])
        for title in ('汇总甲','汇总乙'):
            office.change(dict(action='work-save',revision=office.read()['revision'],item=dict(title=title,tags=['培训'])))
        self.start()
        loc=self.page.locator
        loc('[data-office-tab=brief]').click()
        expect(loc('[data-report-item]')).to_have_count(2)
        loc('#office-report [name=period]').select_option('custom')
        loc('#office-report [name=start]').fill(self.now)
        loc('#office-report [name=end]').fill(self.now)
        loc('#office-report [name=tag]').select_option('培训')
        loc('[data-report-template]').select_option('week')
        loc('[data-report-item]').last.uncheck()
        loc('[data-brief=edit]').click()
        loc('#brief-editor').fill('自选日期的编辑内容')
        loc('[data-office-tab=home]').click()
        expect(loc('#office-list')).to_be_visible()
        loc('[data-office-tab=brief]').click()
        expect(loc('#brief-editor')).to_have_value('自选日期的编辑内容')
        expect(loc('[name=period]')).to_have_value('custom',timeout=1000)
        expect(loc('#office-report [name=tag]')).to_have_value('培训')
        expect(loc('[data-report-template]')).to_have_value('week')
        expect(loc('[data-report-item]').last).not_to_be_checked()
        with self.page.expect_download() as event:
            loc('[data-brief=md]').click()
        self.assertIn(f'{self.now}至{self.now}',event.value.suggested_filename)
        self.page.once('dialog',lambda dialog:dialog.accept())
        loc('[data-brief=edit]').click()
        expect(loc('.office-report-draft')).to_contain_text('周会通报')
        expect(loc('.office-report-selected')).to_contain_text('1 项')

    def test_same_day_item_and_child_followups_share_a_single_calendar_marker(self):
        office=Office(self.store)
        migrate_office_workflow(self.store,office.read()['revision'])
        key=office.change(dict(action='work-save',revision=office.read()['revision'],
                        item=dict(title='归档材料',date=self.now,follow_up=self.now)))['item_id']
        office.change(dict(action='checklist-add',revision=office.read()['revision'],id=key,
                           text='核实名单',follow_up=self.now))
        self.start()
        self.page.set_viewport_size(dict(width=1024,height=900))
        agenda=self.page.locator('.office-agenda button')
        expect(agenda).to_have_count(1)
        self.assertEqual(agenda.inner_text().count('跟进'),1)
        expect(agenda).to_contain_text('截止')
        expect(agenda).to_contain_text('核实名单')
        expect(self.page.locator('.office-dates')).to_contain_text('截止')
        self.assertTrue(self.page.locator('.office-dates').evaluate('e=>e.scrollWidth<=e.clientWidth+1'))

    def test_period_material_and_edited_exports_use_same_text(self):
        office=Office(self.store)
        migrate_office_workflow(self.store, office.read()['revision'])
        saved=office.change(dict(action='work-save', revision=office.read()['revision'],
                                 item=dict(title='汇总测试',date=self.now)))
        key=saved['item_id']
        with self.store.connect() as db:
            db.execute("UPDATE office_work_item_dates SET created_at='2020-10-01T08:30:00+08:00'")
        self.start()
        task=self.page.locator('.office-task')
        task.locator('.office-task-detail > summary').click()
        for value in ('第一次进展','第二次进展'):
            form=task.locator('.office-note-form')
            form.locator('textarea').fill(value)
            form.locator('[name=highlight]').check(timeout=1600)
            form.locator('[type=submit]').click()
            expect(task.locator('.office-timeline')).to_contain_text(value)
        self.page.locator('[data-office-tab=brief]').click()
        box=self.page.locator(f'[data-report-item="{key}"]')
        expect(box).to_be_visible()
        expect(box).not_to_be_checked()
        expect(self.page.locator('[data-report-metric=started] strong')).to_contain_text('0')
        box.check()
        draft=self.page.locator('.office-report-draft')
        expect(draft).to_contain_text('第二次进展')
        expect(draft).not_to_contain_text('第一次进展')
        self.page.locator('[data-report-template]').select_option('week')
        expect(draft).to_contain_text('第二次进展')
        self.page.locator('.office-report-notes summary').click()
        self.page.locator('[data-report-note]').first.check()
        expect(draft).to_contain_text('第一次进展')
        self.page.locator('[data-brief=edit]').click()
        editor=self.page.locator('#brief-editor')
        final='会上跟进\n1. 复核 <甲> & 空格  以及中文。'
        editor.fill(final)
        for kind in ('md','docx'):
            with self.page.expect_download() as event:
                self.page.locator(f'[data-brief={kind}]').click()
            path=Path(self.temp.name)/('report.'+kind)
            event.value.save_as(path)
            if kind=='md':
                self.assertEqual(path.read_text(encoding='utf-8'),final)
            else:
                with ZipFile(path) as doc:
                    self.assertIn('[Content_Types].xml',doc.namelist())
                    root=ElementTree.fromstring(doc.read('word/document.xml'))
                    self.assertEqual([node.text for node in root.iter() if node.tag.endswith('}t')],final.splitlines())
