import json
import unittest

from playwright.sync_api import expect

import browser_workflow
from medical_admin.office import Office


class OfficeChecklistBrowser(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save

    def open_legacy_item(self):
        office = Office(self.store)
        item = dict(title='合成排班核对', kind='tasks', status='进行中', priority='中', date=self.now)
        row = office.change(dict(action='save', item=item, revision=office.read()['revision']))['items'][0]
        row.pop('checklist', None)
        with self.store.connect() as connection:
            connection.execute('UPDATE office_items SET payload=? WHERE id=?',(json.dumps(row),row['id']))
        self.page.locator('#nav a[href="#office"]').click()
        task = self.page.locator('[data-office-item="'+row['id']+'"]')
        task.locator('summary').click()
        return task

    def test_inline_actions_persist_on_closed_items_and_search_child_text(self):
        task = self.open_legacy_item()
        form = task.get_by_role('region', name='子项清单')
        progress = task.locator('summary .office-checklist-progress')
        expect(progress).to_contain_text('0 / 0')
        expect(form).to_contain_text('暂无子项')
        title = '核对 <A组> & 排班'
        form.get_by_role('textbox', name='子项内容').fill(title)
        form.get_by_role('button', name='添加子项').click()
        expect(progress).to_contain_text('0 / 1')
        checkbox = form.get_by_role('checkbox', name=title, exact=True)
        checkbox.focus()
        checkbox.press('Space')
        expect(progress).to_contain_text('1 / 1')
        expect(task.locator('summary .office-row-status')).to_have_text('进行中')
        task.get_by_role('button', name='标记办结').click()
        expect(task).to_have_count(0)
        self.page.locator('[data-office-status="done"]').click()
        expect(task.locator('summary .office-row-status')).to_have_text('已完成')
        self.page.reload()
        self.page.locator('[data-office-status="done"]').click()
        self.page.locator('#office-search').fill('<a组>')
        expect(self.page.locator('#office-list .office-task')).to_have_count(1)
        expect(progress).to_contain_text('1 / 1')
        task.locator('summary').click()
        expect(checkbox).to_be_checked()
        checkbox.uncheck()
        expect(progress).to_contain_text('0 / 1')
        form.get_by_role('button',name='删除子项 '+title).click()
        expect(self.page.locator('#office-list')).to_contain_text('暂无匹配')
        self.page.locator('#office-search').fill('')
        expect(progress).to_contain_text('0 / 0')
        expect(task.locator('summary .office-row-status')).to_have_text('已完成')

    def test_completion_reminder_lists_unchecked_items_before_saving(self):
        task = self.open_legacy_item()
        form = task.get_by_role('region', name='子项清单')
        field = form.get_by_role('textbox', name='子项内容')
        completed = '已核对值班名单'
        unchecked = ['核对 <A组> & 分机', '确认交接时间']
        for title in [completed, *unchecked]:
            field.fill(title)
            form.get_by_role('button', name='添加子项').click()
            expect(form.get_by_role('checkbox', name=title, exact=True)).to_be_visible()
        form.get_by_role('checkbox', name=completed, exact=True).check()
        expect(task.locator('summary .office-checklist-progress')).to_contain_text('1 / 3')

        office = Office(self.store)
        before = office.read()
        finish = task.get_by_role('button', name='标记办结')
        reminder = self.page.get_by_role('dialog', name='办结提醒')
        finish.click()
        expect(reminder).to_be_visible()
        expect(reminder.get_by_role('listitem')).to_have_text(unchecked)
        cancel = reminder.get_by_role('button', name='取消', exact=True)
        expect(cancel).to_be_focused()
        cancel.click()
        expect(reminder).not_to_be_visible()
        expect(finish).to_be_focused()

        finish.click()
        expect(reminder).to_be_visible()
        self.page.keyboard.press('Escape')
        expect(reminder).not_to_be_visible()
        self.assertEqual(office.read()['revision'], before['revision'])
        expect(task.locator('summary .office-row-status')).to_have_text('进行中')

        finish.click()
        reminder.get_by_role('button', name='仍然办结', exact=True).click()
        expect(task).to_have_count(0)
        after = office.read()
        self.assertEqual(after['revision'], before['revision'] + 1)
        self.assertEqual(after['items'][0]['checklist'], before['items'][0]['checklist'])

        self.page.locator('[data-office-status="done"]').click()
        expect(task.locator('summary .office-row-status')).to_have_text('已完成')
        task.get_by_role('button', name='重新打开').click()
        expect(task).to_have_count(0)
        expect(reminder).not_to_be_visible()
        self.assertEqual(office.read()['items'][0]['status'], '待处理')

    def test_conflict_does_not_toggle_and_keeps_other_inline_drafts(self):
        task = self.open_legacy_item()
        key = task.get_attribute('data-office-item')
        form = task.get_by_role('region', name='子项清单')
        field = form.get_by_role('textbox', name='子项内容')
        field.fill('校对科室代号')
        form.get_by_role('button',name='添加子项').click()
        checkbox = form.get_by_role('checkbox',name='校对科室代号')
        expect(checkbox).to_be_visible()
        field.fill('尚未提交的子项')
        task.locator('textarea').fill('尚未提交的备注')
        office = Office(self.store)
        office.change(dict(action='note',id=key,text='另一窗口已保存',revision=office.read()['revision']))
        checkbox.click()
        expect(form.get_by_role('status')).to_contain_text('数据已变化')
        expect(checkbox).not_to_be_checked()
        expect(task.locator('summary .office-checklist-progress')).to_contain_text('0 / 1')
        self.assertFalse(office.read()['items'][0]['checklist'][0]['done'])
        expect(field).to_have_value('尚未提交的子项')
        expect(task.locator('textarea')).to_have_value('尚未提交的备注')
