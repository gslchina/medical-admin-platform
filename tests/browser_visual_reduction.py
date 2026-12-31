"""Shared chrome and office controls on an isolated synthetic workbench."""
import unittest

from playwright.sync_api import expect
import browser_workflow as workflow
from medical_admin.migrations import migrate_office_workflow
from medical_admin.office import Office


class VisualReduction(unittest.TestCase):
    base = workflow.WorkflowBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save

    def office(self):
        p = self.page
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('.office-day.today')).to_be_visible()
        expect(p.locator('.office-sections time')).to_have_attribute('datetime', self.now)
        expect(p.locator('.office-sections time')).to_contain_text('今天 ' + self.now)
        expect(p.locator('.workspace > footer, #page-subtitle, .consult-entry')).to_have_count(0)
        expect(p.locator('#breadcrumb')).to_be_empty()
        return p

    def test_date_reset_and_collapsed_filter_focus(self):
        p = self.office()
        back = p.locator('[data-office=recent]')
        expect(back).to_have_count(0)
        p.locator('[data-office-month="1"]').press('Enter')
        expect(back).to_have_text('回本月')
        back.press('Enter')
        expect(p.locator('.office-day.today')).to_be_focused()
        p.locator('.office-day.today').press('Enter')
        expect(back).to_have_text('返回近期 7 天')
        back.press('Enter')
        expect(back).to_have_count(0)
        more = p.locator('#office-more')
        more.press('Enter')
        p.locator('#office-focus').select_option('important')
        more.press('Enter')
        expect(more).to_have_attribute('aria-expanded', 'false')
        expect(more).to_contain_text('(1)')
        expect(p.locator('#office-extra')).to_be_hidden()
        p.locator('[data-office=clear-mark]').press('Enter')
        expect(more).to_be_focused()
        expect(more).to_have_text('更多筛选')

    def test_filter_labels_fit_and_zero_is_actionable(self):
        p = self.office()
        zero = p.locator('.office-kpi strong.is-zero').first
        expect(zero).to_have_css('color', 'rgb(100, 116, 139)')
        button = p.locator('.office-kpi button').filter(has=p.locator('.is-zero')).first
        button.press('Enter')
        expect(button).to_have_attribute('aria-pressed', 'true')
        for width in (512, 640, 719, 720, 721, 759, 760, 761, 1024, 1280, 1440, 1920):
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width, height=450))
                controls = p.locator('.office-status-switch button, #office-owner, #office-department')
                expect(controls).to_have_count(6)
                clipped = controls.evaluate_all("""nodes => nodes.filter(e => {
                    const s = getComputedStyle(e), ctx = document.createElement('canvas').getContext('2d');
                    ctx.font = s.fontWeight + ' ' + s.fontSize + ' ' + s.fontFamily;
                    const text = e.selectedOptions?.[0].textContent ?? e.textContent;
                    const available = e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight);
                    return ctx.measureText(text).width > available + 0.5 || e.scrollWidth > e.clientWidth;
                }).map(e => e.id || e.textContent)""")
                self.assertEqual(clipped, [])
                self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))

    def test_collapsed_tag_and_mark_clear_independently(self):
        office = Office(self.store)
        migrate_office_workflow(self.store, office.read()['revision'])
        label = '值班<em>排班</em>&专项长标签'
        for name, follow, tags in [('甲', self.now, [label]), ('乙', self.now, []), ('丙', '', [])]:
            office.change(dict(action='work-save', revision=office.read()['revision'],
                               item=dict(title=name, date=self.old, follow_up=follow, tags=tags)))
        p = self.office()
        p.set_viewport_size(dict(width=512, height=384))
        more, hint = p.locator('#office-more'), p.locator('#office-list-filter')
        rows = p.locator('[data-office-item]')
        p.locator('[data-office-kpi=overdue]').press('Enter')
        expect(rows).to_have_count(3)
        more.press('Enter')
        p.locator('#office-focus').select_option('follow')
        expect(rows).to_have_count(2)
        p.locator('#office-tag').select_option(label)
        more.press('Enter')
        expect(rows).to_have_count(1)
        expect(more).to_contain_text('(2)')
        expect(hint).to_contain_text(label)
        expect(hint.locator('em')).to_have_count(0)
        self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        clear = p.locator('[data-office=clear-tag]')
        clear.press('Enter')
        expect(more).to_be_focused()
        expect(rows).to_have_count(2)
        expect(hint).to_contain_text('已逾期且已到跟进日')
        more.press('Enter')
        p.locator('#office-tag').select_option(label)
        more.press('Enter')
        p.locator('[data-office=clear-mark]').press('Enter')
        expect(more).to_be_focused()
        expect(hint).to_contain_text('已逾期')
        expect(hint).to_contain_text(label)
        expect(rows).to_have_count(1)
        p.locator('[data-office=clear-scope]').press('Enter')
        expect(more).to_contain_text('(1)')
        expect(hint).to_contain_text(label)
        p.locator('#office-search').fill('无此匹配项')
        expect(rows).to_have_count(0)
        clear.press('Enter')
        expect(more).to_be_focused()
        expect(more).to_have_text('更多筛选')
        expect(hint).to_contain_text('无此匹配项')
        expect(rows).to_have_count(0)

    def test_department_picker_keeps_full_option_and_keyboard(self):
        name = 'Z' + '合成科室' * 7 + '测试部'
        other = self.save('departments', dict(name='X合成科室', category='临床', status='启用'), self.old)
        key = self.save('departments', dict(name=name, category='临床', status='启用'), self.old)
        p = self.page
        p.reload()
        p.locator('#nav a[href="#departments"]').click()
        picker = p.locator('#department-picker')
        for width in (512, 640):
            p.set_viewport_size(dict(width=width, height=384))
            picker.select_option(key)
            expect(picker).to_have_value(key)
            expect(picker).to_have_css('text-overflow', 'ellipsis')
            expect(picker.locator('option:checked')).to_contain_text(name)
            expect(p.locator('#workspace-title')).to_contain_text(name)
            # Separate native type-ahead searches so Chromium does not search for XZ.
            picker.press('Tab')
            picker.press('x')
            expect(picker).to_have_value(other)
            expect(p.locator('#workspace-title')).to_contain_text('X合成科室')
            picker.press('Tab')
            picker.press('z')
            expect(picker).to_have_value(key)
            expect(p.locator('#workspace-title')).to_contain_text(name)
            self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))
