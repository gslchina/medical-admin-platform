"""Synthetic workday regressions. All servers and stores belong to the test fixtures."""
import unittest
from datetime import date, timedelta
from unittest.mock import patch
from uuid import UUID

from playwright.sync_api import expect

import browser_workflow as workflow
import browser_quality_replies as replies
from medical_admin.migrations import migrate_office_workflow
from medical_admin.office import Office, Training


class Workday(unittest.TestCase):
    base = workflow.WorkflowBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save

    def failure(self):
        p = self.page
        route = '**/api/quality/overview'
        p.route(route, lambda r: r.fulfill(status=503, json={'error': '合成不可用'}))
        p.reload()
        button = p.locator('#quality-home')
        expect(button).to_have_attribute('title', '暂时无法读取待办数，点击进入病历质控重试')
        return button

    def test_dashboard_failure_zero_and_recovery(self):
        button = self.failure()
        expect(button).to_have_text('病历质控 · 待办数暂不可用')
        p = self.page
        route = '**/api/quality/overview'
        for n in (0, 3):
            p.unroute(route)
            p.route(route, lambda r: r.fulfill(json=dict(check=n, review=0, verify=0)))
            p.reload()
            expect(button).to_have_attribute('title', f'当前待直抽 {n}、待审阅 0、待复核 0 条，含其他月份')
            expect(button).to_have_text('病历质控' + (f' · 待办 {n}' if n else ''))

    def ledger(self):
        office = Office(self.store)
        migrate_office_workflow(self.store, office.read()['revision'])

        def change(action, **fields):
            return office.change(dict(action=action, revision=office.read()['revision'], **fields))

        yesterday = (date.today() - timedelta(days=1)).isoformat()
        for name, due, follow in [('联络', yesterday, self.now), ('B', '', self.now),
                                  ('C', yesterday, ''), ('D', '', yesterday)]:
            key = change('work-save', item=dict(title=name, date=due, follow_up=follow))['item_id']
            if name == '联络':
                self.original = key
        change('checklist-add', id=key, text='跟进', follow_up=self.old)
        self.page.evaluate("location.hash='office'")
        self.page.locator('#office-list').wait_for()

    def intersect(self):
        p = self.page
        p.locator('[data-office-kpi=overdue]').press('Enter')
        expect(p.locator('#office-extra')).to_be_hidden()
        p.locator('#office-more').press('Enter')
        p.locator('#office-focus').select_option('follow')

    def test_scope_and_distinct_counts(self):
        self.ledger()
        p = self.page
        expect(p.locator('.office-missed h4')).to_contain_text('1 件 · 2 条')
        self.intersect()
        hint = p.locator('#office-list-filter')
        expect(hint).to_contain_text('已逾期且已到跟进日 · 当前 1 项')
        expect(p.locator('[data-office-item]')).to_have_attribute('data-office-item', self.original)
        hint.get_by_role('button', name='清除已逾期').press('Enter')
        expect(hint).to_contain_text('已到跟进日 · 当前 3 项')
        p.locator('[data-office-kpi=overdue]').press('Enter')
        expect(p.locator('#office-focus')).to_have_value('')
        expect(hint).to_contain_text('已逾期 · 当前 2 项')

    def interrupt(self):
        self.ledger()
        self.intersect()
        p = self.page
        p.locator('#office-search').fill('联络')
        row = p.locator(f'[data-office-item="{self.original}"]')
        row.locator('summary').press('Enter')
        row.locator('[name=note]').fill('原备注')
        child = row.locator('.office-checklist [name=text]')
        child.fill('原子项' * 18)
        p.locator('[data-office=new]').click()
        p.locator('#office-form [name=title]').fill('联络')
        p.locator('#office-form [type=submit]').click()
        expect(p.locator('#office-form')).not_to_be_visible()
        expect(p.locator('#office-search')).to_have_value('')
        return row, child

    def test_interrupt_returns_once_by_id(self):
        row, child = self.interrupt()
        p = self.page
        back = p.get_by_role('button', name='返回原事项')
        back.press('Enter')
        expect(back).to_have_count(0)
        expect(p.locator('#office-search')).to_have_value('联络')
        expect(p.locator('#office-focus')).to_have_value('follow')
        expect(p.locator('[data-office-item]')).to_have_count(1)
        expect(row.locator('[name=note]')).to_have_value('原备注')
        expect(child).to_be_focused()
        expect(child).to_have_value('原子项' * 18)
        child.press('End')
        child.press('1')
        expect(child).to_have_value('原子项' * 18 + '1')
        expect(p.locator('#toast')).to_be_hidden()

    def test_stale_origin_never_selects_namesake(self):
        self.interrupt()
        p = self.page

        def remove(route):
            data = route.fetch().json()
            data['items'] = [r for r in data['items'] if r['id'] != self.original]
            route.fulfill(json=data)

        p.route('**/api/office/work-items', remove)
        p.get_by_role('button', name='返回原事项').press('Enter')
        expect(p.locator('#office-interruption')).to_contain_text('原事项已失效')
        expect(p.locator('.office-task-detail[open]')).to_have_count(0)
        expect(p.locator('#office-search')).to_have_value('')

    def test_cancel_and_attachment_retry_keep_exact_field(self):
        self.ledger()
        self.intersect()
        p = self.page
        row = p.locator(f'[data-office-item="{self.original}"]')
        row.locator('summary').press('Enter')
        for selector in ('.office-note-form [name=note_kind]', '.office-checklist [name=owner_id]',
                         '.office-checklist [name=follow_up]'):
            field = row.locator(selector)
            if field.is_hidden():
                row.locator('[data-check-fields]').click()
            field.focus()
            p.locator('[data-office=new]').click()
            p.keyboard.press('Escape')
            expect(p.locator('[data-office=resume]')).to_have_count(0)
            field.focus()
            p.locator('[data-office=new]').click()
            form = p.locator('#office-form')
            form.locator('[name=title]').fill('联络')
            upload = form.locator('#office-new-files')
            upload.set_input_files(dict(name='empty.txt', mimeType='text/plain', buffer=b''))
            form.locator('[type=submit]').click()
            expect(form.locator('[type=submit]')).to_have_text('重试附件')
            upload.set_input_files(dict(name='ok.txt', mimeType='text/plain', buffer=b'ok'))
            form.locator('[type=submit]').click()
            expect(form).not_to_be_visible()
            p.locator('[data-office=resume]').press('Enter')
            expect(field).to_be_focused()
        self.assertEqual(len(Office(self.store).work_items()['items']), 7)

    def summary(self):
        service = Training(self.store)
        keys = []
        for i in range(3):
            uid = UUID(f'11111111-1111-4111-8111-{i:06d}ab12cd')
            with patch('medical_admin.office.uuid') as ids:
                ids.uuid4.return_value = uid
                result = service.change(dict(action='task', revision=service.read()['revision'],
                    entry=dict(title='同题培训', department=self.a if i < 2 else self.b, start=self.now),
                    first_session=dict(date=self.now, people=[self.person])))
            self.assertEqual(result['id'], 'T-' + str(uid))
            keys.append(result['id'])
        service.change(dict(action='task', revision=service.read()['revision'],
            entry=dict(kind='department', title='合成科室汇总', source='业务学习',
                       department=self.b, start=self.now, end=self.now, events=1, visits=3)))
        p = self.page
        p.evaluate("location.hash='people/training'")
        p.locator('#actions [data-tr=period]').press('Enter')
        p.locator('[data-tr=generate]').press('Enter')
        field = p.locator('#training-period-text')
        field.wait_for()
        return field, keys

    def test_summary_single_result_still_uses_ledger_number(self):
        field, keys = self.summary()
        self.page.locator('#training-period [name=department]').select_option(self.b)
        self.page.locator('[data-tr=generate]').press('Enter')
        expect(field).not_to_contain_text(keys[0])
        self.assertNotIn(keys[1], field.input_value())
        self.assertIn(keys[2], field.input_value())

    def test_summary_preserves_ids_and_selection(self):
        field, keys = self.summary()
        expect(field).to_be_focused()
        for key in keys:
            self.assertIn(key, field.input_value())
        aggregate, = [line for line in field.input_value().splitlines() if '合成科室汇总' in line]
        self.assertNotIn('编号', aggregate)
        self.assertTrue(field.evaluate("""e=>{
            const r=e.getBoundingClientRect(), y=r.top+parseFloat(getComputedStyle(e).paddingTop)+8;
            return r.top>=0 && y<innerHeight && !e.scrollTop && document.elementFromPoint(r.left+12,y)===e;
        }"""))
        field.press('Shift+Tab')
        expect(self.page.locator('[data-tr=generate]')).to_be_focused()
        field.fill('编辑稿')
        self.page.once('dialog', lambda d: d.dismiss())
        self.page.locator('[data-tr=generate]').click()
        expect(field).to_have_value('编辑稿')


class Review(unittest.TestCase):
    base = replies.ReplyComparisonBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    click, fill, mark, start, shot = base.click, base.fill, base.mark, base.start, base.shot
    prepare, reply = base.prepare, base.reply

    def test_blank_review_never_writes(self):
        self.prepare()
        p = self.page
        expect(p.locator('#toast')).to_be_hidden()
        self.reply('原佐证')
        writes = []
        p.on('request', lambda r: writes.append(r.url) if r.method == 'POST' else None)
        field = p.get_by_label('复核意见', exact=True)
        for label in ('退回重新整改', '复核通过并销号'):
            field.fill('   ')
            self.click(label)
            expect(field).to_be_focused()
            expect(field).to_have_attribute('aria-invalid', 'true')
            expect(p.locator('#toast')).to_be_hidden()
        field.fill('意' * 1201)
        self.click('复核通过并销号')
        expect(p.locator('#mq-review-error')).to_contain_text('1200')
        self.assertEqual(writes, [])
        p.route('**/api/quality', lambda r: r.fulfill(status=409, json={'error': '版本冲突'}), times=1)
        field.fill('保留意见')
        self.click('退回重新整改')
        expect(p.locator('#mq-review-error')).to_contain_text('版本冲突')
        expect(field).to_have_value('保留意见')

    def test_refresh_failure_only_retries_read(self):
        self.prepare()
        self.reply('合成佐证')
        actions = []

        def fail_list(route):
            action = route.request.post_data_json['action']
            actions.append(action)
            if action == 'list' and actions.count('list') == 1:
                route.fulfill(status=503, json={'error': '合成读取异常'})
            else:
                route.continue_()

        self.page.route('**/api/quality', fail_list)
        self.fill('复核意见', '核' * 1200)
        self.click('退回重新整改')
        expect(self.page.locator('#quality-workspace')).to_contain_text('退回整改已保存')
        self.click('重新读取')
        expect(self.page.get_by_label('原因分析', exact=True)).to_be_visible()
        self.assertEqual(actions.count('redo'), 1)
