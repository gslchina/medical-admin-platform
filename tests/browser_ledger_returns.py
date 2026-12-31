"""Check the actual focus after dismissal and after replacing ledger rows."""
import unittest

from playwright.sync_api import expect

import browser_consultations as consultations
import browser_integrated_office as office_links
import browser_medical_links as links
import browser_quality_replies as replies
import browser_training as training
from medical_admin.migrations import migrate_office_workflow
from medical_admin.office import Office


def close_then_move(page, target):
    # Use the native queued close event and move on before the next rendering step.
    target.evaluate("""next=>new Promise(resolve=>{
        const d=document.querySelector('#utility');
        d.addEventListener('close',()=>resolve(true),{once:true});
        d.close();
        next.focus();
    })""")
    expect(target).to_be_focused()


class LedgerReturns(unittest.TestCase):
    base = links.MedicalLinks
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    visit, course, change = base.visit, base.course, base.change
    action, save_form = training.TrainingBrowser.action, training.TrainingBrowser.save_form

    def test_office_close_leaves_the_next_action_alone(self):
        office = Office(self.store)
        migrate_office_workflow(self.store, office.read()['revision'])
        office.change(dict(action='work-save', revision=office.read()['revision'], item=dict(title='合成事项')))
        self.visit('office')
        p = self.page
        task = p.locator('#office-list .office-task-detail')
        if not task.evaluate('d=>d.open'):
            task.locator('summary').first.click()
        edit = task.locator('[data-office-edit]')
        edit.press('Enter')
        expect(p.locator('#office-form')).to_be_visible()
        close_then_move(p, task.locator('[data-office-export]'))
        edit.press('Enter')
        p.locator('#office-form [name=title]').fill('原事项修订')
        p.locator('#office-form [type=submit]').click()
        expect(task).to_contain_text('原事项修订')
        expect(edit).to_be_focused()

    def test_training_keep_exact_trigger_on_redraw_and_avoid_the_other_same_title(self):
        first = self.course('111111ab12cd', '未合格')
        second = self.course('222222ab12cd', '未合格')
        self.visit('people/training')
        p = self.page
        query = p.locator('#training-query')
        query.fill('ab12cd')
        buttons = p.locator(f'#training-list [data-tr=detail][data-key="{first}"]')
        buttons.first.press('Enter')
        close_then_move(p, query)
        buttons.first.press('Enter')
        self.action('session')
        p.locator('#training-form [name=label]').fill('合成第二场')
        p.locator('#training-signin').click()
        p.locator(f'#training-picker [data-person-id="{self.person}"]').check()
        self.save_form(preview=True)
        receipt = p.locator('.training-drawer [role=status]').filter(has_text='培训记录已保存')
        expect(receipt).to_be_visible()
        expect(p.locator('#toast')).to_be_hidden()
        p.keyboard.press('Escape')
        expect(buttons.first).to_be_focused()
        expect(query).to_have_value('ab12cd')
        buttons.last.press('Enter')
        expect(receipt).to_have_count(0)
        self.action('edit')
        p.locator('#training-form [name=owner]').fill('合成经办')
        self.save_form()
        p.keyboard.press('Escape')
        expect(buttons.last).to_be_focused()
        p.locator('#training-state').select_option(label='待补考')
        buttons.first.press('Enter')
        self.action('assess')
        p.locator('#training-grades [data-result]').first.select_option('合格')
        self.save_form(preview=True)
        p.keyboard.press('Escape')
        expect(buttons).to_have_count(0)
        expect(p.locator(f'#training-list [data-key="{second}"]').first).to_be_visible()
        expect(query).to_be_focused()
        expect(query).to_have_value('ab12cd')

    def test_allocation_edit_remains_inside_the_scroller_after_save(self):
        ward = self.save('wards', dict(name='合成数量病区', building='合成康复楼', floor='2',
                         count_mode='数量台账', status='启用'), self.old)
        parent = self.save('departments', dict(name='合成康复科', category='临床', status='启用'), self.old)
        dept = self.save('departments', dict(name='合成康复二组', category='临床',
                         status='启用', parent=parent), self.old)
        key = self.save('allocations', dict(ward=ward, department=dept, count=3), self.old)
        p = self.page
        p.set_viewport_size(dict(width=512, height=384))
        p.reload()
        p.goto(self.url + '/#departments')
        p.locator('#department-picker').select_option(parent)
        p.locator('.workspace-tabs [data-workspace-tab=beds]').press('Enter')
        p.locator(f'[data-bed-maintain=allocations][data-department="{dept}"]').press('Enter')
        expect(p.locator('#bed-maintenance-scope')).to_contain_text('合成康复二组')
        edit = p.locator(f'#list-table [data-edit=allocations][data-id="{key}"]')
        self.assertTrue(edit.evaluate("""e=>{
            const w=e.closest('.table-wrap');
            return w.scrollWidth>w.clientWidth;
        }"""))
        old = edit.element_handle()
        edit.press('Enter')
        p.locator('#editor [name=count]').fill('4')
        p.locator('#editor button[type=submit]').press('Enter')
        expect(p.locator('#edit-confirm-back')).to_be_focused()
        p.locator('#edit-confirm-save').press('Enter')
        p.wait_for_function('button=>!button.isConnected', arg=old)
        expect(edit).to_be_focused()
        row = edit.locator('xpath=ancestor::tr')
        expect(row.locator('[data-column=count]')).to_have_text('4')
        receipt = row.locator('[role=status]')
        expect(receipt).to_contain_text('资料已保存，生效日期')
        expect(receipt).to_be_in_viewport(ratio=1)
        expect(p.locator('#toast')).to_be_hidden()
        self.assertTrue(edit.evaluate("""e=>{
            const r=e.getBoundingClientRect(), a=e.closest('.table-wrap').getBoundingClientRect();
            const points=[0.15,0.5,0.85];
            return r.left>=a.left && r.right<=a.right && r.top>=0 && r.bottom<=innerHeight &&
              document.documentElement.scrollWidth<=innerWidth && points.every(x=>points.every(y=>
                e.contains(document.elementFromPoint(r.left+x*r.width,r.top+y*r.height))));
        }"""))
        p.keyboard.press('Enter')
        expect(p.locator('#editor [name=count]')).to_have_value('4')


class ConsultationReturn(unittest.TestCase):
    base = consultations.ConsultationBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    button, field, enter, submit, start = base.button, base.field, base.enter, base.submit, base.start
    enter_archive, upload, phrase = base.enter_archive, base.upload, base.phrase

    def test_immediate_office_return_keeps_the_original_draft_and_its_focus_clear(self):
        self.enter_archive()
        p = self.page
        p.keyboard.press('Escape')
        office_links.LinkedOffice.follow(self, 'consultations', self.now[:7])
        expect(p.locator('#consult-report')).to_be_visible()
        p.set_viewport_size(dict(width=720, height=450))
        p.keyboard.press('Escape')
        p.locator('#consult-status').select_option('材料待补')
        detail = p.locator('#consult-list [data-consult=detail]')
        detail.press('Enter')
        self.upload('合成邀请.txt', b'synthetic invitation')
        p.keyboard.press('Escape')
        expect(detail).to_be_focused()
        detail.press('Enter')
        self.upload('合成审批.txt', b'synthetic approval', '钉钉审批原档')
        p.keyboard.press('Escape')
        expect(p.locator('#consult-query')).to_be_focused()
        expect(p.locator('#consult-list [data-consult=reset]')).to_be_visible()
        expect(p.locator('.consult-ledger > #toast')).to_be_in_viewport(ratio=1)
        p.locator('#breadcrumb .return-office').press('Enter')
        office_links.LinkedOffice.returned(self)
        p.keyboard.press('Tab')
        draft = p.locator('.office-checklist [name=text]')
        expect(draft).to_be_focused()
        expect(p.locator('body > #toast')).to_have_count(1)
        self.assertFalse(p.locator('#toast').is_visible())
        self.assertTrue(draft.evaluate("""e=>{
            const r=e.getBoundingClientRect();
            return r.top>=document.querySelector('.topbar').getBoundingClientRect().bottom &&
                r.bottom+3<=innerHeight && e.contains(document.elementFromPoint(r.right-6,r.bottom-6));
        }"""))
        p.keyboard.press('ArrowRight')
        self.assertTrue(draft.evaluate('e=>e.selectionStart===e.value.length && e.selectionEnd===e.value.length'))
        p.keyboard.press('1')
        expect(draft).to_have_value('未保存子项1')
        p.keyboard.press('Backspace')
        expect(draft).to_have_value('未保存子项')

    def test_archive_receipt_stays_in_detail_and_focus_follows_the_original_row(self):
        self.enter_archive()
        p = self.page
        p.keyboard.press('Escape')
        action = p.locator('#consult-list [data-consult=detail]')
        action.press('Enter')
        self.upload('合成邀请.txt', b'synthetic invitation')
        expect(p.locator('#consult-detail [role=status]')).to_have_text('原档已加密留存')
        expect(p.locator('#toast')).to_be_hidden()
        p.keyboard.press('Escape')
        expect(action).to_be_focused()
        expect(p.locator('#consult-detail [role=status]')).to_have_count(0)


class RedoReceipt(unittest.TestCase):
    base = replies.ReplyComparisonBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    click, fill, mark, start, shot = base.click, base.fill, base.mark, base.start, base.shot
    prepare, reply, redo = base.prepare, base.reply, base.redo

    def test_redo_keeps_prior_proof_readable_and_clears_before_the_next_reply(self):
        self.prepare()
        p = self.page
        p.set_viewport_size(dict(width=512, height=384))
        proof = '合成索引' * 16
        self.reply(proof)
        self.redo('请核对索引')
        receipt = p.locator('#quality-workspace [role=status]').filter(has_text='退回整改已保存')
        expect(receipt).to_have_count(1)
        expect(p.locator('#toast')).to_be_hidden()
        expect(p.get_by_text('落实及佐证　' + proof, exact=True)).to_be_visible()
        self.reply('合成补正索引')
        expect(receipt).to_have_count(0)
        expect(p.locator('#toast')).to_be_hidden()
