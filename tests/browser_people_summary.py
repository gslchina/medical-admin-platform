"""People list, read-only summary and the original personnel editor in an isolated browser."""
import unittest

from playwright.sync_api import expect

import browser_workflow


class PeopleSummary(unittest.TestCase):
    base = browser_workflow.WorkflowBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    tearDown = base.tearDown
    save, asof, record = base.save, base.asof, base.record

    def setUp(self):
        self.base.setUp(self)
        self.loc = self.page.locator
        self.other = self.save('people', dict(employee_no='0002', name='测试医生', category='医生',
                               department=self.a, status='在职', grade='初级', title='合成<b>职称</b>'), self.recent)
        self.card = self.loc('#people-summary')
        self.rows = self.loc('#list-table tbody tr')

    def start(self):
        self.page.evaluate('() => refresh()')
        self.loc('#nav [href="#data/people"]').click()
        expect(self.rows.first).to_be_visible()

    def row(self, key):
        return self.rows.filter(has=self.loc(f'[data-select="{key}"]'))

    def summary(self, key):
        return self.row(key).locator('[data-person-summary]')

    def only(self, name):
        expect(self.loc('dialog[open]')).to_have_count(1)
        expect(self.loc('#' + name)).to_be_visible()

    def check_card(self, key, number):
        expect(self.card).to_be_visible()
        expect(self.card).to_have_attribute('data-id', key)
        expect(self.card).to_contain_text(number)
        expect(self.summary(key)).to_have_attribute('aria-expanded', 'true')
        expect(self.loc('[data-person-summary][aria-expanded=true]')).to_have_count(1)
        expect(self.card.locator('input,select,textarea,[data-edit],[data-new]')).to_have_count(0)
        expect(self.card.locator('[data-detail=people]')).to_have_attribute('data-id', key)

    def test_same_name_keyboard_and_original_details(self):
        self.start()
        for key, number in [(self.person, '0001'), (self.other, '0002')]:
            row = self.row(key)
            self.assertIn(number, row.locator('[data-select]').get_attribute('aria-label'))
            self.assertIn(number, self.summary(key).get_attribute('aria-label'))
            expect(row.locator('td')).to_have_count(9)
        self.assertFalse(self.card.is_visible())
        self.summary(self.person).press('Enter')
        self.check_card(self.person, '0001')
        expect(self.card).to_contain_text('外科')
        self.summary(self.other).press('Space')
        self.check_card(self.other, '0002')
        expect(self.card).to_contain_text('合成<b>职称</b>')
        expect(self.card.locator('b')).to_have_count(0)
        expect(self.loc('.selection:checked')).to_have_count(0)
        full = self.card.locator('[data-detail=people]')
        full.press('Enter')
        self.only('detail')
        expect(self.loc('#detail')).to_have_attribute('data-id', self.other)
        self.page.keyboard.press('Escape')
        expect(full).to_be_focused()
        self.card.get_by_role('button', name='收起人员摘要').click()
        expect(self.card).to_be_hidden()
        expect(self.summary(self.other)).to_be_focused()
        self.summary(self.other).press('Enter')
        self.page.keyboard.press('Escape')
        expect(self.card).to_be_hidden()
        expect(self.summary(self.other)).to_be_focused()

    def test_dated_identity_rotation_filters_sort_and_route(self):
        self.save('rotations', dict(person=self.other, department=self.b, start=self.recent,
                                    end=self.now, status='有效'), self.recent)
        self.start()
        self.summary(self.other).click()
        expect(self.card).to_contain_text('正式所属')
        expect(self.card).to_contain_text('内科')
        expect(self.card).to_contain_text('当前科室')
        expect(self.card).to_contain_text('外科')
        expect(self.card).to_contain_text('轮转')
        sort = self.loc('[data-sort=employee_no]')
        sort.click()
        sort.press('Enter')
        expect(sort).to_be_focused()
        self.check_card(self.other, '0002')
        self.loc('#grade-filter').select_option('副高')
        expect(self.card).to_be_hidden()
        expect(self.card).to_be_empty()
        self.loc('#grade-filter').select_option('')
        expect(self.card).to_be_hidden()
        self.summary(self.person).click()
        self.asof(self.old)
        self.check_card(self.person, '0001')
        expect(self.card).to_contain_text(self.old)
        expect(self.card).to_contain_text('主治医师')
        expect(self.card).not_to_contain_text('副主任医师')
        self.asof(self.now)
        self.summary(self.other).click()
        self.asof(self.old)
        expect(self.card).to_be_empty()
        self.summary(self.person).click()
        self.loc('#search').fill('无此人员')
        expect(self.card).to_be_empty()
        expect(self.loc('[data-action=export]')).to_be_disabled()
        self.loc('#search').fill('')
        self.summary(self.person).click()
        self.loc('[data-personnel-tab=activities]').click()
        expect(self.card).to_have_count(0)
        self.loc('[data-personnel-tab=people]').click()
        expect(self.card).to_be_hidden()

    def test_page_selection_and_batch_preview_are_separate(self):
        extra = self.store.apply([dict(entity='people', effective=self.old, data=dict(
            employee_no=f'B{i:04}', name='测试医生', category='医生', department=self.a,
            status='在职')) for i in range(201)])['ids']
        self.start()
        self.loc('[data-sort=employee_no]').click()
        self.summary(self.person).click()
        self.loc('[data-list-page="1"]').click()
        expect(self.rows).to_have_count(3)
        expect(self.card).to_be_empty()
        self.summary(extra[-1]).press('Enter')
        self.row(extra[-1]).locator('[data-select]').press('Space')
        expect(self.card).to_be_empty()
        expect(self.summary(extra[-1])).to_be_hidden()
        self.loc('[data-list-page="-1"]').click()
        self.loc('#select-all').check()
        expect(self.loc('#selection-count')).to_contain_text('已选 201 条')
        self.loc('[data-action=bulk]').click()
        expect(self.loc('#bulk-preview li')).to_have_count(201)
        expect(self.loc('#bulk-preview')).to_contain_text('B0200')
        expect(self.loc('#bulk-preview')).not_to_contain_text('B0199')
        self.page.keyboard.press('Escape')
        self.loc('#select-results').click()
        expect(self.loc('#selection-count')).to_contain_text('已选 203 条')
        self.loc('#clear-selection').click()
        expect(self.loc('#select-all')).to_be_focused()
        expect(self.summary(self.person)).to_be_visible()
        expect(self.card).to_be_hidden()

    def test_long_row_narrow_fallback_and_focus(self):
        key = self.save('people', dict(employee_no='000107', name='合成长姓名用于验证多个人员操作与末列的位置',
                        department=self.a, status='在职', category='医生', title='合成长职称' * 5), self.old)
        self.start()
        self.page.set_viewport_size(dict(width=1920, height=900))
        self.summary(key).click()
        self.check_card(key, '000107')
        close = self.card.get_by_role('button', name='收起人员摘要')
        close.focus()
        row = self.row(key)
        detail = row.locator('td:last-child [data-detail=people]')
        for width in (1024, 512, 1280, 1440):
            self.page.set_viewport_size(dict(width=width, height=768))
            expect(self.card).to_be_hidden()
            if width == 1024:
                expect(detail).to_be_focused()
            expect(row.locator('td')).to_have_count(9)
            self.assertTrue(row.evaluate("""r => {
                const box=r.closest('.table-wrap');
                return box.scrollWidth<=box.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth
                    && [...r.cells].every(c=>c.getBoundingClientRect().width>0);
            }"""))
            detail.press('Enter')
            self.only('detail')
            self.page.keyboard.press('Escape')
            expect(detail).to_be_focused()
        expect(self.summary(key)).to_be_visible()

    def test_professional_form_confirm_and_return_one_layer_at_a_time(self):
        self.start()
        self.summary(self.person).click()
        entry = self.row(self.other).locator('td:last-child [data-detail=people]')
        entry.press('Enter')
        self.only('detail')
        change = self.loc('#detail [data-person-change=professional]')
        change.press('Enter')
        self.only('editor')
        title = self.loc('#editor [name=title]')
        title.fill('合成新职称')
        submit = self.loc('#editor button[type=submit]')
        submit.click()
        self.only('edit-confirm')
        self.page.keyboard.press('Escape')
        self.only('editor')
        expect(submit).to_be_focused()
        expect(title).to_have_value('合成新职称')
        self.page.once('dialog', lambda d: d.dismiss())
        self.page.keyboard.press('Escape')
        expect(title).to_have_value('合成新职称')
        submit.click()
        self.loc('#edit-confirm-save').click()
        expect(self.loc('#detail-content')).to_contain_text('合成新职称')
        self.only('detail')
        expect(change).to_be_focused()
        self.page.keyboard.press('Escape')
        expect(entry).to_be_focused()
        self.check_card(self.other, '0002')
        expect(self.card).to_contain_text('合成新职称')
        self.assertEqual(self.record()['title'], '副主任医师')

    def test_cancel_and_late_editor_do_not_reopen_another_person(self):
        self.start()
        entry = self.row(self.person).locator('[data-column=name] button')
        entry.press('Enter')
        change = self.loc('#detail [data-person-change=department]')
        change.click()
        self.only('editor')
        self.page.keyboard.press('Escape')
        self.only('detail')
        expect(change).to_be_focused()
        held = []
        self.page.route('**/api/state?date=*', held.append, times=1)
        with self.page.expect_request('**/api/state?date=*'):
            change.click()
        self.page.keyboard.press('Escape')
        expect(entry).to_be_focused()
        self.row(self.other).locator('[data-column=name] button').click()
        with self.page.expect_response('**/api/state?date=*'):
            held[0].continue_()
        self.page.evaluate('() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
        self.only('detail')
        expect(self.loc('#detail')).to_have_attribute('data-id', self.other)

    def test_deep_keyboard_return_and_resize_keep_the_current_row(self):
        more = self.store.apply([dict(entity='people', effective=self.old, data=dict(
            employee_no=f'D{i:04}', name='合成同名', category='医生', department=self.a, status='在职'))
            for i in range(160)])['ids']
        self.start()
        self.loc('[data-sort=employee_no]').click()
        self.page.set_viewport_size(dict(width=1440, height=800))
        selected, other = more[120:122]
        button = self.summary(selected)
        button.scroll_into_view_if_needed()
        button.press('Enter')
        self.check_card(selected, 'D0120')
        close = self.card.locator('[data-summary-close]')
        expect(close).to_be_focused()
        self.page.keyboard.press('Shift+Tab')
        expect(button).to_be_focused()
        check = self.row(selected).locator('[data-select]')
        check.press('Space')
        expect(self.card).to_be_hidden()
        expect(check).to_be_focused()
        self.assertTrue(check.evaluate("""el => {
            const b=el.getBoundingClientRect();
            return el===document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
        }"""))
        check.press('Space')
        self.summary(other).focus()
        self.page.set_viewport_size(dict(width=1280, height=800))
        expect(self.row(other).locator('td:last-child [data-detail]')).to_be_focused()

    def test_detail_review_conflict_keeps_draft_and_returns_to_same_action(self):
        self.start()
        self.summary(self.other).press('Enter')
        full = self.card.locator('[data-detail=people]')
        full.press('Enter')
        change = self.loc('#detail [data-person-change=professional]')
        change.press('Enter')
        self.only('editor')
        self.loc('#editor [name=title]').fill('待核对职称')
        self.loc('#editor button[type=submit]').click()
        self.only('edit-confirm')
        expect(self.loc('#edit-preview')).to_contain_text('0002')
        before = len(self.store.history('people', self.other))
        self.save('people', dict(self.record(), title='另一次维护'), self.now, self.person)
        self.loc('#edit-confirm-save').click()
        self.only('editor')
        expect(self.loc('#form-error')).not_to_be_empty()
        expect(self.loc('#editor [name=title]')).to_have_value('待核对职称')
        self.assertEqual(len(self.store.history('people', self.other)), before)
        self.page.once('dialog', lambda dialog: dialog.accept())
        self.page.keyboard.press('Escape')
        self.only('detail')
        expect(change).to_be_focused()
        self.page.keyboard.press('Escape')
        expect(full).to_be_focused()

    def test_inflight_detail_save_keeps_one_busy_drawer_until_commit(self):
        self.start()
        self.summary(self.other).click()
        self.card.locator('[data-detail=people]').click()
        self.loc('#detail [data-person-change=professional]').click()
        self.loc('#editor [name=title]').fill('合成等待保存')
        self.loc('#editor button[type=submit]').click()
        self.only('edit-confirm')
        held = []
        self.page.route('**/api/save', held.append, times=1)
        before = len(self.store.history('people', self.other))
        with self.page.expect_request('**/api/save'):
            self.loc('#edit-confirm-save').click()
        try:
            self.assertTrue(self.loc('#editor').is_visible())
            self.only('edit-confirm')
            expect(self.loc('#edit-confirm-save')).to_be_disabled()
            self.page.keyboard.press('Escape')
            self.page.evaluate("""() => document.querySelector('#edit-form')
                .requestSubmit(document.querySelector('#edit-confirm-save'))""")
            self.only('edit-confirm')
            self.assertEqual(len(self.store.history('people', self.other)), before)
        finally:
            held[0].continue_()
        expect(self.loc('#editor')).to_be_hidden()
        expect(self.loc('#detail-content')).to_contain_text('合成等待保存')
        self.assertEqual(len(self.store.history('people', self.other)), before + 1)
        self.only('detail')

    def test_saved_person_leaving_filter_returns_to_search_without_summary(self):
        self.start()
        self.loc('#status-filter').select_option('目前在岗')
        self.loc('#search').fill('0002')
        self.summary(self.other).click()
        self.card.locator('[data-detail=people]').click()
        self.loc('#detail [data-person-change=status]').click()
        self.loc('#editor [name=status]').select_option('退休')
        self.loc('#editor button[type=submit]').click()
        self.loc('#edit-confirm-save').click()
        expect(self.loc('#row-count')).to_contain_text('0 条记录')
        self.only('detail')
        expect(self.loc('#detail-title')).to_contain_text('0002')
        self.page.keyboard.press('Escape')
        expect(self.loc('#search')).to_be_focused()
        expect(self.loc('#search')).to_have_value('0002')
        expect(self.loc('#status-filter')).to_have_value('目前在岗')
        expect(self.card).to_be_empty()
        self.assertEqual(self.record(self.other)['status'], '退休')

    def test_saved_person_refresh_failure_does_not_offer_stale_detail(self):
        self.start()
        self.summary(self.other).click()
        self.card.locator('[data-detail=people]').click()
        self.loc('#detail [data-person-change=professional]').click()
        self.loc('#editor [name=title]').fill('已保存但读回失败')
        self.loc('#editor button[type=submit]').click()
        self.only('edit-confirm')
        before = len(self.store.history('people', self.other))
        self.page.route('**/api/state?date=*', lambda route: route.fulfill(
            status=503, content_type='application/json', body='{"error":"synthetic read failure"}'), times=1)
        self.loc('#edit-confirm-save').click()
        expect(self.loc('#toast')).to_contain_text('资料已保存，页面刷新失败')
        expect(self.loc('dialog[open]')).to_have_count(0)
        expect(self.card).to_be_empty()
        expect(self.loc('#search')).to_be_focused()
        self.assertEqual(len(self.store.history('people', self.other)), before + 1)
        self.assertEqual(self.record(self.other)['title'], '已保存但读回失败')

    def test_maintenance_actions_reuse_one_drawer_and_keep_the_same_record(self):
        self.start()
        self.summary(self.other).click()
        self.card.locator('[data-detail=people]').click()
        for attr in ('data-edit=people', 'data-new=activities', 'data-new=rotations', 'data-settle'):
            with self.subTest(attr=attr):
                trigger = self.loc(f'#detail > .dialog-foot [{attr}]')
                trigger.press('Enter')
                self.only('editor')
                if attr.startswith('data-new'):
                    expect(self.loc('#editor [name=person]')).to_have_value(self.other)
                else:
                    expect(self.loc('#edit-title')).to_contain_text('0002')
                self.page.keyboard.press('Escape')
                self.only('detail')
                expect(trigger).to_be_focused()
                expect(self.loc('#detail')).to_have_attribute('data-id', self.other)
        self.page.keyboard.press('Escape')
        self.check_card(self.other, '0002')

    def test_lock_clears_person_name_from_related_department_return(self):
        self.start()
        self.loc('#search').fill('0002')
        self.summary(self.other).click()
        self.card.locator('[data-detail=people]').click()
        self.loc('#detail [data-detail=departments]').first.click()
        expect(self.loc('#detail-back')).to_contain_text('测试医生')
        self.context.clear_cookies()
        self.assertTrue(self.page.evaluate("""() => {
            lockWorkstation();
            return !query && !personSummaryId && !detailTrail.length &&
                !document.querySelector('#detail-back').textContent.includes('测试医生');
        }"""))
        expect(self.page).to_have_url(self.url + '/locked')

    def test_lock_drops_personal_view_state_before_navigation(self):
        self.start()
        self.loc('#search').fill('测试医生')
        self.summary(self.other).click()
        self.card.locator('[data-detail=people]').click()
        self.loc('[data-person-change=professional]').click()
        self.loc('#editor [name=title]').fill('未保存的职称')
        self.context.clear_cookies()
        self.assertTrue(self.page.evaluate("""() => {
            lockWorkstation();
            return !query && !personSummaryId && !selected.size && !visibleRows.length &&
                !document.querySelector('#people-summary') && !document.querySelector('#detail-title').textContent &&
                !document.querySelector('#edit-title').textContent && !document.querySelector('#form-fields').textContent;
        }"""))
        expect(self.page).to_have_url(self.url + '/locked')
        expect(self.loc('#login-locked-notice')).to_be_visible()
        self.assertEqual(self.record(self.other)['title'], '合成<b>职称</b>')
