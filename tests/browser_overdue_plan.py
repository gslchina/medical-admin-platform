"""Direct handling must round-trip through the original activities editor and selector."""
import unittest

from playwright.sync_api import expect

import browser_workbench_navigation as nav


class OverduePlan(unittest.TestCase):
    base = nav.WorkbenchNavigation
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp = base.setUp
    tearDown = base.tearDown
    save, day, asof = base.save, base.day, base.asof
    person_row, away = base.person_row, base.away

    def seed(self, multiple=False):
        self.who = self.person_row('0017', name='合成同名', department=self.a)
        self.first = self.away(self.who, -12, -2, kind='进修', notes='保留原备注')
        if multiple:
            self.second = self.away(self.who, -11, -1, kind='培训',
                                    destination='合成支援点 <b>同名</b>', notes='二条备注')
        self.page.reload()
        self.trigger = self.page.locator('[data-plan-overdue]')
        expect(self.trigger).to_be_visible()

    def row(self, key, date=None):
        return self.store.current(date or self.now)['activities'][key]

    def start(self, key, mode='returned'):
        p = self.page
        if not p.locator('#utility').is_visible():
            self.trigger.click()
        p.locator(f'[data-plan-check="{key}"]').press('Enter')
        p.locator(f'[data-plan-mode="{mode}"]').press('Enter')
        expect(p.locator('#editor')).to_be_visible()
        expect(p.locator('dialog[open]')).to_have_count(1)
        return p.locator(f'#editor [name={mode}]')

    def preview(self):
        p = self.page
        p.locator('#editor button[type=submit]').click()
        expect(p.locator('#edit-confirm-back')).to_be_focused()
        expect(p.locator('dialog[open]')).to_have_count(1)
        return p.locator('#edit-confirm-save')

    def test_adjacent_names_keep_the_matching_employee_visible_with_each_action(self):
        p = self.page
        self.seed(True)
        other = self.person_row('0018', name='合成同名', department=self.a)
        third = self.away(other, -8, -1, kind='培训', destination='合成支援点 <b>同名</b>')
        numbers = {self.first: '0017', self.second: '0017', third: '0018'}
        p.reload()
        expect(self.trigger).to_be_visible()
        for width, height in [(512, 384), (640, 360), (720, 450)]:
            p.set_viewport_size(dict(width=width, height=height))
            self.trigger.press('Enter')
            actions = p.locator('[data-plan-check]')
            expect(actions).to_have_count(3)
            expect(actions.first).to_be_in_viewport(ratio=0.99)
            expect(p.locator('.plan-item small').first).to_be_in_viewport(ratio=0.99)
            order = actions.evaluate_all('buttons=>buttons.map(b=>b.dataset.planCheck)')
            self.assertCountEqual(order, numbers)
            for key, sequence in [('Tab', order), ('Shift+Tab', order[-2::-1])]:
                for item in sequence:
                    p.keyboard.press(key)
                    button = p.locator(f'[data-plan-check="{item}"]')
                    expect(button).to_be_focused()
                    identity = button.locator('.plan-subject')
                    self.assertEqual(identity.count(), 1)
                    expect(identity).to_have_text('合成同名 · ' + numbers[item])
                    expect(button).to_be_in_viewport(ratio=0.99)
                    expect(identity).to_be_in_viewport(ratio=0.99)
                    self.assertTrue(button.evaluate("""b => {
                        const r = b.getBoundingClientRect();
                        return [r.left+6, r.right-6].every(x => [r.top+6, r.bottom-6]
                            .every(y => b.contains(document.elementFromPoint(x,y))));
                    }"""))
            p.keyboard.press('Escape')
            expect(self.trigger).to_be_focused()
        self.start(third)
        self.preview().click()
        expect(p.locator('[data-plan-check]')).to_have_count(2)
        self.assertEqual(self.row(third)['returned'], self.now)
        self.assertFalse(self.row(self.second)['returned'])

    def test_one_person_two_items_historical_view_and_notice_after_extension(self):
        p = self.page
        self.seed(True)
        at = self.day(-4)
        self.asof(at)
        p.locator('#cockpit-category').select_option('临床')
        p.locator('[data-cockpit-mode=grades]').click()
        p.locator('[data-cockpit-sort]').click()
        dept = p.locator(f'[data-cockpit-select="{self.a}"]')
        dept.click()
        self.trigger.click()
        expect(p.locator('#plan-alert-list tbody tr')).to_have_count(1)
        expect(p.locator('[data-plan-check]')).to_have_count(2)
        expect(p.locator('#plan-alert-list')).to_contain_text('0017')
        expect(p.locator('#plan-alert-list')).to_contain_text('<b>同名</b>')
        expect(p.locator('#plan-alert-list b')).to_have_count(0)
        expect(self.start(self.second)).to_have_value(self.now)
        expect(p.locator('#editor [name=_effective]')).to_have_value(self.now)
        save = self.preview()
        expect(p.locator('#edit-preview')).to_contain_text('0017')
        expect(p.locator('#edit-preview')).to_contain_text('培训')
        self.assertFalse(self.row(self.second)['returned'])
        save.click()
        expect(p.locator('#plan-alert-list [data-plan-check]')).to_have_count(1)
        expect(p.locator(f'[data-plan-check="{self.first}"]')).to_be_visible()
        self.assertEqual(self.row(self.second)['returned'], self.now)
        self.assertEqual(self.row(self.second)['notes'], '二条备注')
        self.assertFalse(self.row(self.first)['returned'])
        self.assertFalse(self.row(self.second, at)['returned'])
        self.start(self.first, 'end').fill(self.day(7))
        self.preview().click()
        expect(p.locator('dialog[open]')).to_have_count(0)
        expect(self.trigger).to_have_count(0)
        expect(p.locator('[data-plan-today]')).to_be_focused()
        expect(p.locator('[data-plan-today]')).to_contain_text('1 人')
        expect(p.locator('#asof')).to_have_value(at)
        expect(p.locator('#cockpit-category')).to_have_value('临床')
        expect(p.locator('[data-cockpit-mode=grades]')).to_have_attribute('aria-pressed', 'true')
        expect(p.locator('[data-cockpit-sort]')).to_have_attribute('aria-pressed', 'false')
        expect(dept).to_have_attribute('aria-pressed', 'true')
        self.assertEqual(self.row(self.first)['end'], self.day(7))
        self.assertEqual(self.row(self.first)['notes'], '保留原备注')
        self.assertEqual(self.row(self.first, at)['end'], self.day(-2))

    def test_repeated_name_selection_and_early_return_do_not_touch_other_record(self):
        p = self.page
        self.seed()
        other = self.person_row('0018', name='合成同名', department=self.b)
        key = self.away(other, -12, -2, kind='进修')
        p.reload()
        expect(self.trigger).to_contain_text('2 人')
        date = self.start(key)
        expect(p.locator('#editor')).to_contain_text('0018')
        date.fill(self.day(-3))
        expect(p.locator('#editor [name=_effective]')).to_have_value(self.day(-3))
        self.preview().click()
        expect(p.locator('#plan-alert-list')).to_contain_text('0017')
        expect(p.locator('#plan-alert-list')).not_to_contain_text('0018')
        self.assertFalse(self.row(self.first)['returned'])
        self.assertEqual(self.row(key)['returned'], self.day(-3))
        self.assertFalse(self.row(key, self.day(-4))['returned'])
        p.keyboard.press('Escape')
        expect(self.trigger).to_be_focused()

    def test_keyboard_cancel_and_dirty_form_retain_focus_and_values(self):
        p = self.page
        self.seed()
        field = self.start(self.first, 'end')
        field.fill(self.day(9))
        self.preview()
        p.keyboard.press('Escape')
        expect(field).to_have_value(self.day(9))
        expect(p.locator('#editor button[type=submit]')).to_be_focused()
        p.once('dialog', lambda d: d.dismiss())
        p.keyboard.press('Escape')
        expect(field).to_have_value(self.day(9))
        p.once('dialog', lambda d: d.accept())
        p.keyboard.press('Escape')
        expect(p.locator(f'[data-plan-check="{self.first}"]')).to_be_focused()
        p.keyboard.press('Escape')
        expect(self.trigger).to_be_focused()
        self.assertEqual(self.row(self.first)['end'], self.day(-2))
        p.locator('[data-plan-today]').click()
        expect(p.locator('#plan-alert-list')).to_be_visible()
        expect(p.locator('[data-plan-check]')).to_have_count(0)

    def test_last_extension_outside_window_repeated_submit_writes_once(self):
        p = self.page
        self.seed()
        writes = []
        p.on('request', lambda r: writes.append(r.post_data_json)
             if r.url.endswith('/api/save') else None)
        date = self.start(self.first, 'end')
        expect(date).to_have_attribute('min', self.now)
        date.fill(self.day(-1))
        p.locator('#editor button[type=submit]').click()
        self.assertFalse(writes)
        date.fill(self.day(8))
        save = self.preview()
        save.evaluate('(button) => {button.click(); button.click()}')
        expect(p.locator('dialog[open]')).to_have_count(0)
        expect(p.locator('[data-plan-today]')).to_have_count(0)
        expect(p.locator('#main-content')).to_be_focused()
        self.assertEqual([r.get('preview', False) for r in writes], [True, False])
        self.assertEqual(writes[0]['changes'], writes[1]['changes'])
        self.assertEqual(writes[1]['changes'][0]['effective'], self.now)
        self.assertEqual(self.row(self.first)['end'], self.day(8))

    def test_failed_read_retries_only_original_then_stale_choice_requires_refresh(self):
        p = self.page
        self.seed(True)
        self.trigger.click()
        p.route('**/api/state?date=*', lambda r: r.abort(), times=1)
        p.locator(f'[data-plan-check="{self.second}"]').click()
        expect(p.locator('[data-plan-read-again]')).to_be_visible()
        self.save('activities', dict(self.row(self.second), returned=self.now), self.now, self.second)
        p.locator('[data-plan-read-again]').click()
        expect(p.locator('[data-plan-refresh]')).to_be_visible()
        expect(p.locator('#editor')).not_to_be_visible()
        p.locator('[data-plan-refresh]').click()
        expect(p.locator('[data-plan-check]')).to_have_count(1)
        expect(p.locator(f'[data-plan-check="{self.first}"]')).to_be_visible()
        self.assertFalse(self.row(self.first)['returned'])

    def test_conflicting_save_cannot_replay_preview(self):
        p = self.page
        self.seed()
        self.start(self.first)
        save = self.preview()
        self.save('activities', dict(self.row(self.first), end=self.day(9)), self.now, self.first)
        save.click()
        expect(p.locator('[data-plan-refresh]')).to_be_visible()
        expect(save).not_to_be_visible()
        p.locator('[data-plan-refresh]').click()
        expect(p.locator('dialog[open]')).to_have_count(0)
        expect(self.trigger).to_have_count(0)
        self.assertEqual(self.row(self.first)['end'], self.day(9))
        self.assertFalse(self.row(self.first)['returned'])

    def test_unreadable_save_result_cannot_be_submitted_twice(self):
        p = self.page
        self.seed()
        self.start(self.first)
        save = self.preview()
        sent = []

        def truncate_response(route):
            sent.append(route.request.post_data_json)
            response = route.fetch()
            self.assertEqual(response.status, 200)
            route.fulfill(status=200, body='{', content_type='application/json')

        p.route('**/api/save', truncate_response)
        save.click()
        expect(p.locator('[data-plan-refresh]')).to_be_visible()
        expect(p.locator('#utility')).to_contain_text('避免重复提交')
        expect(save).not_to_be_visible()
        p.locator('[data-plan-refresh]').click()
        expect(p.locator('dialog[open]')).to_have_count(0)
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.row(self.first)['returned'], self.now)
        expect(self.trigger).to_have_count(0)

    def test_navigation_during_confirmation_does_not_retarget_the_draft(self):
        p = self.page
        self.seed()
        original = p.url
        date = self.start(self.first, 'end')
        date.fill(self.day(2))
        self.preview()
        p.evaluate("location.hash = 'data/people'")
        expect(p).to_have_url(original)
        expect(p.locator('#edit-confirm')).to_be_visible()
        p.keyboard.press('Escape')
        expect(date).to_have_value(self.day(2))
        p.once('dialog', lambda d: d.accept())
        p.keyboard.press('Escape')
        p.keyboard.press('Escape')
        expect(self.trigger).to_be_focused()
        self.assertEqual(self.row(self.first)['end'], self.day(-2))

    def test_refresh_failure_after_commit_is_read_only(self):
        p = self.page
        self.seed()
        self.start(self.first)
        save = self.preview()
        p.route('**/api/state?date=*', lambda route: route.abort(), times=1)
        save.click()
        expect(p.locator('#utility')).to_contain_text('已登记返回')
        expect(p.locator('#utility')).to_contain_text('无需重新提交')
        revision = self.store.view(self.now)['revision']
        p.locator('[data-plan-refresh]').click()
        expect(p.locator('dialog[open]')).to_have_count(0)
        self.assertEqual(self.store.view(self.now)['revision'], revision)
        self.assertEqual(self.row(self.first)['returned'], self.now)
        expect(self.trigger).to_have_count(0)

    def test_earlier_version_is_never_backfilled_from_later_notes(self):
        p = self.page
        self.seed()
        self.save('activities', dict(self.row(self.first), notes='昨天更新'),
                  self.day(-1), self.first)
        p.reload()
        date = self.start(self.first)
        date.fill(self.day(-3))
        p.locator('#editor button[type=submit]').click()
        expect(p.locator('#form-error')).to_contain_text('历史版本')
        expect(p.locator('#edit-confirm')).not_to_be_visible()
        self.assertEqual(self.row(self.first, self.day(-3))['notes'], '保留原备注')
        self.assertEqual(self.row(self.first)['notes'], '昨天更新')
        self.assertFalse(self.row(self.first)['returned'])

    def test_midnight_and_lock_invalidate_old_preview(self):
        p = self.page
        self.seed()
        self.start(self.first)
        save = self.preview()
        p.clock.set_fixed_time(self.day(1)+'T12:00:00+08:00')
        save.click()
        expect(p.locator('[data-plan-refresh]')).to_be_visible()
        expect(p.locator('#utility')).to_contain_text('日期')
        self.assertFalse(self.row(self.first)['returned'])
        p.locator('[data-plan-refresh]').click()
        expect(p.locator('[data-plan-check]')).to_have_count(1)
        self.start(self.first)
        self.preview()
        # The locked login page redirects a still authenticated browser to the workspace.
        self.context.clear_cookies()
        cleared = p.evaluate("""() => {
            lockWorkstation();
            return notice === null && editorContext === null && planFlow === null &&
                !document.querySelector('#utility-content').textContent &&
                !document.querySelector('#edit-preview').textContent &&
                !document.querySelector('#form-fields').textContent;
        }""")
        self.assertTrue(cleared)
        expect(p).to_have_url(self.url + '/locked')
        expect(p.locator('#login-locked-notice')).to_be_visible()
        expect(p.locator('dialog[open]')).to_have_count(0)
        self.assertFalse(self.row(self.first)['returned'])
