"""V3 surfaces and interaction states in the real, isolated A3 workbench."""
import unittest

from playwright.sync_api import expect

import browser_workflow as bw
from medical_admin.quality import Quality


class WorkbenchVisuals(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def assert_return_visible(self, target):
        expect(target).to_be_focused()
        self.assertTrue(target.evaluate("""e => {
            const r = e.getBoundingClientRect();
            const header = document.querySelector('.topbar').getBoundingClientRect();
            return r.top >= header.bottom && r.bottom <= innerHeight &&
                   e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
        }"""))

    def test_quality_returns_to_the_same_record_and_action(self):
        quality = Quality(self.store)
        task = dict(month='2026-11', due='2026-11-25', mode='direct', kind='running',
                    source='合成清单', method='mixed', inspectors=[], rate='100',
                    rows=[dict(ref=f'QC-{i:04}', dept='内科', event='01') for i in range(1, 8)])
        plan = quality.change(dict(task, action='preview'))
        quality.change(dict(task, action='publish', seed=plan['settings']['seed'],
                            workRevision=plan['workRevision'], fingerprint=plan['fingerprint']))
        page = self.page
        page.clock.set_fixed_time('2026-11-16T04:00:00Z')
        page.set_viewport_size(dict(width=512, height=384))
        page.goto(self.url + '/#quality')
        page.reload()
        todos = page.locator('.mq-todo')
        expect(todos).to_have_count(5)
        source = todos.nth(3)
        original = source.inner_text()
        source.press('Enter')
        page.get_by_role('button', name='‹ 返回', exact=True).press('Enter')
        self.assert_return_visible(source)
        self.assertEqual(source.inner_text(), original)
        page.get_by_role('button', name='全部 7', exact=True).press('Enter')
        search = page.get_by_label('筛选明细')
        search.fill('QC-0006')
        row = page.locator('.mq-table tbody tr').filter(has_text='QC-0006')
        for trigger in (row.locator('button').last, row.locator('button').first):
            trigger.press('Enter')
            page.get_by_role('button', name='‹ 返回', exact=True).press('Enter')
            expect(search).to_have_value('QC-0006')
            self.assert_return_visible(trigger)

    def test_ward_workspace_reopens_at_selected_ward_after_maintenance(self):
        for name in ('合成一病区', '合成二病区'):
            self.save('wards', dict(name=name, building='1号楼', floor='2层',
                                     status='启用', count_mode='数量台账'), self.old)
        page = self.page
        page.set_viewport_size(dict(width=512, height=384))
        page.goto(self.url + '/#beds/workspace')
        page.reload()
        ward = page.locator('[data-ward-select]').filter(has_text='合成二病区')
        ward.press('Enter')
        page.locator('.bed-view-switch [data-go="beds/beds"]').press('Enter')
        expect(page.locator('.bed-view-switch [data-go="beds/beds"]')).to_have_attribute('aria-pressed', 'true')
        page.locator('.bed-view-switch [data-go="beds/workspace"]').press('Enter')
        expect(ward).to_have_attribute('aria-pressed', 'true')
        self.assert_return_visible(ward)

    def test_contact_return_exposes_the_whole_row_below_the_toolbar(self):
        identity = self.save('contacts', dict(name='合成门诊', kind='公用', phone='0012', status='启用'), self.old)
        page = self.page
        page.set_viewport_size(dict(width=512, height=384))
        page.goto(self.url + '/#contacts')
        page.reload()
        row = page.locator(f'tr[data-contact-row="{identity}"]')
        row.evaluate('e=>window.scrollBy(0, e.getBoundingClientRect().top - 30)')
        row.locator('[data-detail]').last.press('Enter')
        expect(page.locator('#detail')).to_be_visible()
        page.keyboard.press('Escape')
        self.assert_return_visible(row)

    def test_a3_pages_share_a_workspace_distinct_from_navigation(self):
        page = self.page
        for label, route in bw.WorkflowBrowser.A3_LINKS:
            with self.subTest(page=label):
                link = page.locator(f'#nav a[href="#{route}"]')
                link.click()
                expect(link).to_have_attribute('aria-current', 'page')
                expect(page.locator('.app-header')).to_have_css('background-color', 'rgb(255, 255, 255)')
                expect(link).to_have_css('background-color', 'rgb(239, 246, 255)')
                surface = page.locator('.workspace').evaluate("""e => [
                    getComputedStyle(e).backgroundColor, e.clientHeight >= innerHeight,
                    document.documentElement.scrollWidth <= innerWidth
                ]""")
                self.assertEqual(surface, ['rgb(236, 244, 252)', True, True])

    def test_record_focus_and_selection_outlast_hover_and_reflow(self):
        page = self.page
        page.locator('#nav a[data-section=people]').click()
        ledger = page.locator('[data-personnel-table="people"]')
        row = ledger.locator('tbody tr').filter(has=page.locator(f'[data-select="{self.person}"]'))
        checkbox = row.locator('input[type=checkbox]')
        expect(checkbox).to_be_visible()
        head = ledger.locator('th').first
        self.assertEqual(head.evaluate('e=>getComputedStyle(e).backgroundColor'), 'rgb(235, 244, 255)')
        self.assertEqual(row.locator('td').first.evaluate('e=>getComputedStyle(e).borderBottomColor'),
                         'rgb(222, 228, 235)')
        checkbox.focus()
        expect(row).to_have_css('background-color', 'rgb(223, 237, 255)')
        checkbox.press('Space')
        expect(checkbox).to_be_checked()
        page.locator('#nav a[aria-current=page]').focus()
        row.hover()
        expect(row).to_have_css('background-color', 'rgb(223, 237, 255)')
        self.assertIn('rgb(29, 78, 216)', row.evaluate('e=>getComputedStyle(e).boxShadow'))
        page.set_viewport_size(dict(width=512, height=384))
        expect(row).to_have_css('display', 'grid')
        expect(row).to_have_css('background-color', 'rgb(223, 237, 255)')
        expect(row).to_contain_text('0001')
        checkbox.uncheck()
        ledger.locator('#select-all').focus()
        page.mouse.move(0, 0)
        expect(checkbox).not_to_be_checked()
        expect(row).not_to_have_css('background-color', 'rgb(223, 237, 255)')

    def test_contact_numbers_share_space_without_losing_copy_targets(self):
        identity = self.save('contacts', dict(name='合成值班室', kind='公用', department=self.a,
                                             phone='00123456789', short_phone='0012', status='启用'), self.old)
        page = self.page
        page.goto(self.url + '/#contacts')
        page.reload()  # The fixture changed after the initial client snapshot.
        row = page.locator(f'tr[data-contact-row="{identity}"]')
        numbers = row.locator('[data-quick-copy]')
        expect(numbers).to_have_text(['00123456789', '0012'])
        for width in (1440, 1024, 512):
            with self.subTest(width=width):
                page.set_viewport_size(dict(width=width, height=768))
                boxes = numbers.evaluate_all('items=>items.map(e=>e.getBoundingClientRect().toJSON())')
                main, extension = boxes
                self.assertTrue(all(b['height'] >= 44 and b['width'] >= 44 for b in boxes))
                self.assertTrue(main['right'] <= extension['left'] or main['bottom'] <= extension['top'])
                if width == 1440:
                    self.assertAlmostEqual(main['y'], extension['y'], delta=1)
                for button in row.locator('.row-actions button').all():
                    self.assertGreaterEqual(button.bounding_box()['height'], 44)
                self.assertLessEqual(row.bounding_box()['height'], 250 if width == 512 else 100)
                self.assertTrue(row.evaluate('e=>e.scrollWidth <= e.clientWidth + 1'))

    def test_long_department_heading_has_room_before_the_maintenance_action(self):
        name = '合成心血管与呼吸系统疾病多学科联合诊疗中心'
        dept = self.save('departments', dict(name=name, category='临床', status='启用'), self.old)
        page = self.page
        page.goto(self.url + '/#departments')
        page.reload()
        page.locator(f'[data-workspace-department="{dept}"]').click()
        title = page.locator('#workspace-title')
        action = page.locator('.workspace-department-heading > button')
        expect(title).to_have_text(name)
        expect(action).to_contain_text(name)
        for width in (1440, 1024, 960, 512):
            with self.subTest(width=width):
                page.set_viewport_size(dict(width=width, height=768))
                lines = title.evaluate('e=>e.clientHeight/parseFloat(getComputedStyle(e).lineHeight)')
                self.assertLessEqual(lines, 2.1)
                a, b = title.bounding_box(), action.bounding_box()
                self.assertTrue(a['x'] + a['width'] <= b['x'] or a['y'] + a['height'] <= b['y'])
                self.assertLessEqual(b['x'] + b['width'], width)

    def test_composition_keeps_both_series_while_hovered(self):
        page = self.page
        ring = page.locator('.composition-ring')
        expect(ring).to_be_visible()
        read = 'e=>getComputedStyle(e).backgroundImage'
        before = ring.evaluate(read)
        ring.hover()
        self.assertEqual(ring.evaluate(read), before)
        self.assertIn('conic-gradient', before)
        self.assertIn('rgb(48, 114, 228)', before)
        self.assertIn('rgb(16, 127, 122)', before)

    def test_samples_use_live_tokens_and_keyboard_return(self):
        page = self.page
        page.goto(self.url + '/styleguide.html')
        opener = page.locator('[data-sample-drawer]')
        expect(opener).to_be_visible()
        self.assertEqual(page.locator('[data-pattern]').count(), 6)
        self.assertEqual(page.locator('[data-density]').count(), 3)
        expect(page.locator('h1')).to_have_css('color', 'rgb(17, 47, 80)')
        expect(page.locator('input[placeholder="请输入姓名"]')).to_have_css('border-top-color', 'rgb(100, 132, 161)')
        opener.press('Enter')
        expect(page.locator('dialog[open]')).to_have_count(1)
        page.keyboard.press('Escape')
        expect(opener).to_be_focused()
        page.locator('[data-sample-save]').click()
        required = page.locator('#sample-required')
        expect(required).to_be_focused()
        required.fill('合成值班室')
        expect(page.locator('#sample-error')).to_be_hidden()
        page.locator('[data-sample-save]').click()
        expect(page.locator('#sample-toast')).to_contain_text('校验通过')
        page.locator('[data-sample-reset]').click()
        expect(required).to_have_value('')
        page.locator('[data-sample-confirm]').press('Enter')
        expect(page.locator('dialog[open]')).to_have_count(1)
        page.keyboard.press('Escape')
        expect(page.locator('[data-sample-confirm]')).to_be_focused()
        self.assertEqual(page.evaluate('document.documentElement.scrollWidth'), page.viewport_size['width'])
