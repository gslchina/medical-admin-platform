"""A3 workbench acceptance with a disposable database and local browser only."""
import re
import unittest

from playwright.sync_api import expect

import browser_1b_idle_session as idle
import browser_personnel_workspace as personnel
import browser_workflow as bw
from phase0_support import login


LINKS = [
    ('全院总览', 'dashboard'), ('日常办公', 'office'),
    ('人员管理', 'data/people'), ('业务培训', 'people/training'),
    ('会诊管理', 'consultations'), ('医疗技术管理', 'technology'),
    ('病历质控', 'quality'), ('科室管理', 'departments'),
    ('病区与床位', 'beds/workspace'), ('院内通讯录', 'contacts'),
    ('数据管理', 'data'),
]


class WorkbenchNavigation(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save
    asof = bw.WorkflowBrowser.asof
    field = bw.WorkflowBrowser.field
    submit = bw.WorkflowBrowser.submit
    day = personnel.PersonnelWorkspace.day
    person_row = personnel.PersonnelWorkspace.person_row
    away = personnel.PersonnelWorkspace.away
    stage = personnel.PersonnelWorkspace.stage

    def selected(self, label):
        nav = self.page.locator('#nav')
        expect(nav.locator('.active')).to_have_text([label])
        expect(nav.locator('[aria-current="page"]')).to_have_text([label])

    def go(self, route):
        self.page.evaluate('route => location.hash = route', route)
        expect(self.page).to_have_url(self.url + '/#' + route)

    def test_contact_headers_fit_after_sort_and_phone_text_is_readable(self):
        p=self.page
        key=self.save('contacts',dict(name='合成检查',kind='公用',department=self.a,
                      phone='001234567890',short_phone='0008',status='启用'),self.old)
        p.goto(self.url+'/#contacts')
        p.reload()
        row=p.locator(f'[data-contact-row="{key}"]')
        expect(row).to_be_visible()
        for width in (1920,1440,1280,1024,960,720,512):
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width,height=820))
                sort=p.locator('.contacts-table [data-sort=status]')
                sort.click()
                expect(sort).to_have_text(re.compile('查看日状态 [↑↓]'))
                clipped=p.evaluate("""() => {
                    const headers=[...document.querySelectorAll('.contacts-table th')];
                    return headers.filter(th=>th.scrollWidth>th.clientWidth+1 ||
                        [...th.querySelectorAll('button')].some(b=>b.getBoundingClientRect().right>
                            th.getBoundingClientRect().right+1)).map(th=>th.textContent);
                }""")
                self.assertEqual(clipped,[])
                self.assertTrue(row.locator('.phone').evaluate_all("""buttons=>buttons.every(b=>{
                    const r=document.createRange();r.selectNodeContents(b);
                    const cell=b.closest('td').getBoundingClientRect();
                    return [...r.getClientRects()].every(rect=>rect.left>=cell.left-1&&rect.right<=cell.right+1);
                })"""))
                self.assertEqual(p.evaluate('document.documentElement.scrollWidth-innerWidth'),0)

    def test_replaced_roster_keeps_category_count_and_drill_down_together(self):
        p=self.page
        expect(p.locator('.composition-bar')).to_be_visible()
        p.evaluate("""() => {
            const person=state.data.people[0];
            state.data.people=[{...person,category:'医技',name:'合成新名单'},
                {...person,id:'retired',status:'退休',name:'合成已退休'}];
            departmentWorkspace.render();
        }""")
        expect(p.locator('[data-cockpit-category-list=doctors] strong')).to_have_text('0')
        expect(p.locator('[data-cockpit-category-list=technicians] strong')).to_have_text('1')
        p.locator('[data-cockpit-category-list=technicians]').click()
        expect(p.locator('#utility-content')).to_contain_text('合成新名单')
        expect(p.locator('#utility-content')).not_to_contain_text('合成已退休')

    def test_sidebar_groups_destinations_and_history(self):
        p = self.page
        nav = p.locator('#nav')
        expect(nav.locator('a')).to_have_text([label for label, _ in LINKS])
        expect(nav.locator('.nav-title')).to_have_text(['人员与培养', '医政管理', '医疗质量与安全', '科室与资源'])
        expect(nav.locator('.nav-title:is(a,button,[tabindex]), .nav-title :is(a,button)')).to_have_count(0)
        self.selected('全院总览')
        for label, route in LINKS:
            with self.subTest(label=label):
                link = nav.get_by_role('link', name=label, exact=True)
                expect(link).to_have_attribute('href', '#' + route)
                link.click()
                expect(p).to_have_url(self.url + '/#' + route)
                self.selected(label)
                expect(p.locator('#page-title')).to_have_text(label)
                if route == 'data/people':
                    expect(p.locator('[data-personnel-tab].active')).to_have_text('全部人员')
                    expect(p.locator('#list-table')).to_contain_text('测试医生')
                elif route == 'quality':
                    expect(p.locator('#quality-workspace .mq-metric')).to_have_count(6)
                    expect(p.locator('#actions')).to_contain_text('派发检查')
                elif route == 'beds/workspace':
                    expect(p.locator('.ward-workspace')).to_be_visible()
                    expect(p.locator('#actions [data-new]')).to_have_count(0)
                elif route == 'data':
                    expect(p.locator('.data-tabs button')).to_have_text(['导入导出', '备份恢复', '历史与纠错', '系统设置'])
                    expect(p.locator('[data-import="people"]')).to_be_visible()
        p.go_back()
        self.selected('院内通讯录')
        p.go_forward()
        self.selected('数据管理')

    def test_four_first_screens_keep_overview_and_today_actions_visible(self):
        # A3.1 archived first screens and MASTER_SPEC 3.3, 8. Measure the rendered
        # layout, not the CSS variables that produce it. Allow scrollbar width to vary.
        p = self.page
        self.store.apply([
            dict(entity='departments', effective=self.old,
                 data=dict(name=f'合成专科{n}', category='临床', status='启用'))
            for n in range(8)
        ])
        self.away(self.person_row('0097'), -10, -1)
        p.emulate_media(reduced_motion='reduce')
        p.reload()
        expect(p.locator('.cockpit-chart-row')).to_have_count(10)
        overdue = p.locator('[data-plan-overdue]')
        expect(overdue).to_contain_text('1 人')
        for width, height, rail, top, chart_height, rows, gap in (
            (1920, 1080, 240, 282, 456, 7, 20),
            (1440, 900, 218, 278, 414, 6, 16),
            (1280, 720, 204, 248, 368, 5, 16),
            (1024, 768, 180, 246, 368, 5, 14),
        ):
            with self.subTest(viewport=(width, height)):
                p.set_viewport_size(dict(width=width, height=height))
                expect(overdue).to_be_in_viewport(ratio=1)
                expect(p.locator('[data-plan-today]')).to_be_in_viewport(ratio=1)
                expect(p.locator('.workspace-stats > .stat')).to_have_count(5)
                stats = p.locator('.workspace-stats').bounding_box()
                chart = p.locator('.overview-departments').bounding_box()
                panel = p.locator('#cockpit-selection').bounding_box()
                self.assertAlmostEqual(p.locator('.app-header').bounding_box()['width'], rail, delta=1)
                self.assertAlmostEqual(chart['x'], stats['x'], delta=1)
                self.assertAlmostEqual(stats['y'] + stats['height'] + gap, top, delta=1)
                self.assertAlmostEqual(panel['x'] + panel['width'], stats['x'] + stats['width'], delta=1)
                self.assertAlmostEqual(panel['x'] - chart['x'] - chart['width'], gap, delta=1)
                self.assertAlmostEqual(chart['width'], panel['width'] * (1.4 if width == 1024 else 1.47), delta=1)
                for card in (chart, panel):
                    self.assertAlmostEqual(card['y'], top, delta=1)
                    self.assertAlmostEqual(card['height'], chart_height, delta=1)
                    self.assertLessEqual(card['y'] + card['height'], height)
                ring = p.locator('.composition-ring').bounding_box()
                self.assertAlmostEqual(ring['width'], ring['height'], delta=1)
                visible = p.locator('.cockpit-bars').evaluate("""box => {
                    const bounds = box.getBoundingClientRect();
                    return [...box.querySelectorAll('.cockpit-chart-row')].filter(row => {
                        const r = row.getBoundingClientRect();
                        return r.top >= bounds.top - 1 && r.bottom <= bounds.bottom + 1;
                    }).length;
                }""")
                self.assertEqual(visible, rows)
                self.assertEqual(p.evaluate('document.documentElement.scrollWidth - innerWidth'), 0)
                overdue.click()
                expect(p.locator('#plan-alert-list tbody tr')).to_have_count(1)
                p.keyboard.press('Escape')
                expect(overdue).to_be_focused()

    def test_bookmarks_keep_their_views_and_only_one_section(self):
        p = self.page
        for route, section, visible in (
            ('people', '人员管理', '[data-personnel-tab="people"].active'),
            ('data/people/active', '人员管理', '#status-filter'),
            ('data/people/on-duty', '人员管理', '#status-filter'),
            ('rotations', '人员管理', '[data-personnel-tab="rotations"].active'),
            ('rotations/current', '人员管理', '#actions [data-action="export"]'),
            ('data/activities', '人员管理', '#activity-mode'),
            ('people/flow', '人员管理', '[data-personnel-tab="flow"].active'),
            ('data/training', '业务培训', '#content'),
            ('people/training', '业务培训', '#content'),
            ('consultations', '会诊管理', '#content'),
            ('technology', '医疗技术管理', '#technology-workspace'),
            ('data/departments', '科室管理', '#actions [data-new="departments"]'),
            ('data/buildings', '病区与床位', '#actions [data-new="buildings"]'),
            ('beds', '病区与床位', '[data-tab="beds"].active'),
            ('beds/workspace', '病区与床位', '.ward-workspace'),
            ('beds/beds', '病区与床位', '[data-tab="beds"].active'),
            ('beds/config?section=buildings', '病区与床位', '#actions [data-new="buildings"]'),
            ('data/exchange', '数据管理', '[data-import="people"]'),
            ('data/backups', '数据管理', '[data-action="backup"]'),
        ):
            with self.subTest(route=route):
                self.go(route)
                self.selected(section)
                expect(p.locator(visible)).to_be_visible()
                if route.startswith('data/people/'):
                    status = '在职' if route.endswith('/active') else '目前在岗'
                    expect(p.locator('#status-filter')).to_have_value(status)
        p.reload()
        expect(p.locator('[data-action="restore"]')).to_be_visible()
        self.selected('数据管理')
        p.locator('#nav a[href="#data/people"]').click()
        p.locator('.personnel-tabs a[href="#people/training"]').click()
        self.selected('业务培训')
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('#office-calendar')).to_be_visible()
        expect(p.locator('#office-workspace a[href="#consultations"]')).to_have_count(0)
        p.locator('#nav a[href="#consultations"]').click()
        self.selected('会诊管理')

    def test_dated_people_lists_and_return_to_each_actual_trigger(self):
        p = self.page
        other = self.person_row('0042', department=self.a, category='医技')
        self.away(other, -70, 2)
        p.reload()
        self.asof(self.old)
        for target, number, status in (
            ('.workspace-stats [data-go="data/people/active"]', 2, '在职'),
            ('.composition-ring', 2, '在职'),
            ('.composition-duty-chart button', 2, '目前在岗'),
        ):
            p.locator(target).click()
            self.selected('人员管理')
            expect(p.locator('#status-filter')).to_have_value(status)
            expect(p.locator('#list-table tbody tr')).to_have_count(number)
            expect(p.locator('#list-table')).to_contain_text('0042')
            p.locator('.return-overview').click()
            expect(p.locator(target)).to_be_focused()
            expect(p.locator('#asof')).to_have_value(self.old)
        self.asof(self.now)
        p.locator('.workspace-stats [data-go="data/people/on-duty"]').click()
        expect(p.locator('#list-table tbody tr')).to_have_count(1)
        expect(p.locator('#list-table')).to_contain_text('0001')
        expect(p.locator('#list-table')).not_to_contain_text('0042')
        p.go_back()
        self.selected('全院总览')
        expect(p.locator('.workspace-stats [data-go="data/people/on-duty"]')).to_be_focused()

    def test_department_scope_and_chart_survive_drill_and_back(self):
        p = self.page
        self.asof(self.old)
        p.locator('#cockpit-category').select_option('临床')
        p.locator('[data-cockpit-mode="grades"]').click()
        expect(p.locator('[data-cockpit-sort]')).to_have_attribute('aria-pressed', 'true')
        p.locator('[data-cockpit-sort]').click()
        row = p.locator(f'[data-cockpit-select="{self.a}"]')
        row.click()
        panel = p.locator('#cockpit-selection')
        expect(panel.locator('h3')).to_have_text('内科')
        expect(panel.locator('.composition-total')).to_contain_text('1')
        panel.locator('.composition-ring').click()
        expect(p.locator('#utility-content')).to_contain_text('0001')
        p.keyboard.press('Escape')
        panel.locator('[data-overview-department]').click()
        self.selected('科室管理')
        p.locator('.return-overview').click()
        expect(panel.locator('[data-overview-department]')).to_be_focused()
        expect(p.locator('#asof')).to_have_value(self.old)
        expect(p.locator('#cockpit-category')).to_have_value('临床')
        expect(p.locator('[data-cockpit-mode="grades"]')).to_have_attribute('aria-pressed', 'true')
        expect(p.locator('[data-cockpit-sort]')).to_have_attribute('aria-pressed', 'false')
        expect(row).to_have_attribute('aria-pressed', 'true')
        panel.locator('[data-cockpit-clear]').click()
        expect(row).to_be_focused()
        expect(panel.locator('h3')).to_have_text('全院人员构成')

    def test_today_reminders_and_medical_drill_use_independent_dates(self):
        p = self.page
        late = self.person_row('0017')
        due = self.person_row('0023')
        self.away(late, -10, -1)
        self.away(late, -10, -2)
        self.away(due, -8, 7)
        self.stage(due, -8, 6)
        revision = self.store.view(self.now)['revision']
        p.reload()
        self.asof(self.day(-4))
        today = p.locator('[data-plan-today]')
        overdue = p.locator('[data-plan-overdue]')
        expect(today).to_contain_text('2 人')
        expect(overdue).to_contain_text('1 人')
        plan = p.locator('[data-cockpit-activity="overdue"]')
        expect(plan.locator('strong')).to_have_text('0')
        overdue.click()
        rows = p.locator('#plan-alert-list tbody tr')
        expect(rows).to_have_count(1)
        for text in ('0017', self.day(-1), self.day(-2)):
            expect(rows).to_contain_text(text)
        expect(p.locator('#utility-content')).to_contain_text(self.now)
        p.keyboard.press('Escape')
        expect(overdue).to_be_focused()
        today.click()
        expect(rows).to_have_count(2)
        expect(rows.filter(has_text='0023')).to_have_count(1)
        p.keyboard.press('Escape')
        for route in ('office', 'people/training', 'consultations', 'data/backups'):
            self.go(route)
            expect(p.locator('#asof')).to_be_hidden()
            expect(p.locator('#footer-date')).to_contain_text(self.now)
        self.go('data')
        expect(p.locator('.date-label')).to_have_text('导出快照日期')
        expect(p.locator('#asof')).to_have_value(self.day(-4))
        self.go('dashboard')
        p.locator('#today').click()
        expect(plan.locator('strong')).to_have_text('1')
        plan.click()
        expect(p.locator('#activity-mode')).to_have_value('overdue')
        self.assertEqual(p.evaluate('window.scrollY'), 0)
        # Two underlying events for a single person. Neither the headcount nor rows can be summed.
        expect(p.locator('#list-table tbody tr')).to_have_count(2)
        expect(p.locator('#list-table')).not_to_contain_text('0023')
        p.locator('.return-overview').click()
        expect(plan).to_be_focused()
        expect(p.locator('#asof')).to_have_value(self.now)
        self.assertEqual(self.store.view(self.now)['revision'], revision)

    def test_search_keyboard_returns_to_result_and_outside_click_closes(self):
        p = self.page
        p.locator('#nav a[href="#departments"]').click()
        p.keyboard.press('/')
        search = p.locator('#global-search')
        popup = p.locator('#global-search-popover')
        expect(search).to_be_focused()
        search.fill('测试医生')
        result = p.locator('#global-results [data-detail]').first
        expect(result).to_be_visible()
        search.press('ArrowDown')
        expect(result).to_be_focused()
        p.keyboard.press('Enter')
        expect(p.locator('#detail')).to_be_visible()
        expect(popup).to_be_hidden()
        p.keyboard.press('Escape')
        expect(result).to_be_focused()
        p.keyboard.press('Escape')
        expect(popup).to_be_hidden()
        expect(search).to_be_focused()
        expect(search).to_have_value('测试医生')
        search.click()
        expect(popup).to_be_visible()
        p.locator('.sidebar-foot').click()
        expect(popup).to_be_hidden()
        self.selected('科室管理')

    def test_compact_keyboard_menu_and_account(self):
        p = self.page
        for width in (768, 512, 390):
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width, height=768))
                toggle = p.locator('[data-cockpit-menu]')
                toggle.click()
                expect(toggle).to_have_attribute('aria-expanded', 'true')
                expect(p.locator('.workspace')).to_have_js_property('inert', True)
                expect(p.locator('#nav a.active')).to_be_focused()
                p.keyboard.press('End')
                expect(p.locator('#nav a[href="#data"]')).to_be_focused()
                p.keyboard.press('Escape')
                expect(toggle).to_be_focused()
                expect(toggle).to_have_attribute('aria-expanded', 'false')
                toggle.press('Enter')
                p.keyboard.press('Home')
                p.keyboard.press('ArrowDown')
                p.keyboard.press('ArrowDown')
                p.keyboard.press('Enter')
                self.selected('人员管理')
                expect(p.locator('.workspace')).to_have_js_property('inert', False)
                expect(p.locator('#list-table')).to_be_visible()
                p.locator('.account-menu summary').click()
                for action in ('change-password', 'logout', 'shutdown'):
                    expect(p.locator('#' + action)).to_be_visible()
                p.keyboard.press('Escape')
                expect(p.locator('#logout')).to_be_hidden()
                self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                self.go('dashboard')

    def test_explicit_sidebar_navigation_releases_department_and_person_filters(self):
        p = self.page
        first = self.person_row('N01', department=self.a)
        p.reload()
        self.go('departments')
        p.locator(f'[data-workspace-department="{self.a}"]').click()
        p.locator('.workspace-tabs [data-workspace-tab="people"]').click()
        p.locator(f'[data-workspace-related="people"][data-id="{first}"]').click()
        expect(p.locator('#editor')).to_be_visible()
        p.keyboard.press('Escape')
        expect(p.locator('[data-return-department]')).to_be_visible()
        expect(p.locator('#filter')).to_have_value(self.a)
        expect(p.locator('#list-table tbody tr')).to_have_count(1)
        entry = p.locator('#nav a[href="#data/people"]')
        entry.click()
        expect(p.locator('[data-return-department]')).to_have_count(0)
        expect(p.locator('#filter')).to_have_value('')
        expect(p.locator('#list-table tbody tr')).to_have_count(2)
        p.locator('#search').fill('N01')
        expect(p.locator('#list-table tbody tr')).to_have_count(1)
        entry.click()
        expect(p.locator('#search')).to_have_value('')
        expect(p.locator('#list-table tbody tr')).to_have_count(2)

    def test_return_recalls_original_date_chart_and_focus_after_history_navigation(self):
        p = self.page
        self.asof(self.old)
        p.locator('[data-cockpit-mode="beds"]').click()
        source = p.locator('.composition-ring')
        source.click()
        expect(p.locator('.return-overview')).to_be_visible()
        p.locator('#status-filter').select_option('')
        self.asof(self.now)
        expect(p.locator('#list-table')).to_contain_text('外科')
        p.locator('.return-overview').click()
        expect(source).to_be_focused()
        expect(p.locator('#asof')).to_have_value(self.old)
        expect(p.locator('[data-cockpit-mode="beds"]')).to_have_attribute('aria-pressed', 'true')
        p.locator('[data-cockpit-mode="table"]').click()
        p.go_back()
        self.selected('人员管理')
        expect(p.locator('.return-overview')).to_be_visible()
        p.go_forward()
        expect(source).to_be_focused()
        expect(p.locator('[data-cockpit-mode="beds"]')).to_have_attribute('aria-pressed', 'true')

    def test_large_projected_grade_count_fits_and_uses_the_same_selector(self):
        p = self.page
        # Isolate typography in memory with a matching projection. No large database is written.
        p.evaluate("""() => {
            const sample = state.data.people[0];
            const ids = Array.from({length: 99999}, (_, index) => String(index));
            state.data.people = ids.map(id => ({...sample, id, grade: '正高'}));
            const group = {ids, count: ids.length};
            const people = state.medical_metrics.people;
            Object.assign(people, {employed: group, doctors: group, on_duty: group});
            people.grades['副高'] = {ids: [], count: 0};
            people.grades['正高'] = group;
            Object.assign(state.stats, {people: group.count, doctors: group.count});
            departmentWorkspace.render();
        }""")
        for width in (1920, 1440, 1280, 1024, 390):
            p.set_viewport_size(dict(width=width, height=1000))
            grade = p.locator('[data-cockpit-grade="正高"]')
            expect(grade.locator('strong')).to_have_text('99999')
            expect(grade.locator('.grade-percentage')).to_have_text('100.0%')
            self.assertTrue(grade.evaluate('e => e.scrollWidth <= e.clientWidth + 1'), width)
            self.assertTrue(p.locator('.cockpit-grade-card').evaluate('e => e.scrollWidth <= e.clientWidth + 1'), width)
            self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'), width)


    def test_account_signout_and_reentry_from_compact_sidebar(self):
        p = self.page
        p.set_viewport_size(dict(width=390, height=844))
        p.locator('[data-cockpit-menu]').click()
        p.locator('#nav a[href="#contacts"]').click()
        self.selected('院内通讯录')
        menu = p.locator('.account-menu summary')
        menu.focus()
        p.keyboard.press('Enter')
        p.locator('#change-password').click()
        expect(p.locator('#password-form')).to_be_visible()
        p.keyboard.press('Escape')
        expect(p.locator('#utility')).to_be_hidden()
        menu.click()
        p.locator('#logout').click()
        expect(p.locator('#password')).to_be_visible()
        expect(p.locator('#nav, #global-search, #content')).to_have_count(0)
        p.locator('#password').fill('workflow-test-password')
        p.locator('#login-submit').click()
        expect(p.locator('.workspace-stats')).to_be_visible()
        p.locator('[data-cockpit-menu]').click()
        expect(p.locator('#nav a')).to_have_text([label for label, _ in LINKS])
        self.selected('全院总览')

    def test_search_overlay_leaves_home_layout_in_place_at_four_widths(self):
        p = self.page
        for index in range(20):
            self.person_row(f'SE{index:02}', department=self.a, name=f'合成检索{index:02}')
        p.reload()
        search = p.locator('#global-search')
        popup = p.locator('#global-search-popover')
        blocks = p.locator('.workspace-stats > .stat, .cockpit-principal')

        def boxes():
            return blocks.evaluate_all('es => es.map(e => [e.offsetLeft, e.offsetTop, e.offsetWidth, e.offsetHeight])')

        for width in (1440, 1024, 768, 390):
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width, height=1000))
                search.fill('')
                p.evaluate('window.scrollTo(0,0)')
                before = boxes()
                search.fill('合成检索')
                expect(popup).to_be_visible()
                p.locator('[data-search-more="people"]').click()
                p.locator('#search-include-inactive').check()
                self.assertEqual(boxes(), before)
                self.assertLessEqual(popup.bounding_box()['height'], 360)
                self.assertTrue(p.locator('#global-results').evaluate('e => e.scrollHeight > e.clientHeight'))
                search.fill('合成检索不存在')
                expect(p.locator('#global-results')).to_contain_text('没有匹配结果')
                self.assertEqual(boxes(), before)
                search.fill('合成检索')
                search.press('ArrowDown')
                expect(p.locator('#global-results [data-detail]').first).to_be_focused()
                # The A3 popover is anchored above the heading. Click below it on the page background.
                lower = popup.bounding_box()
                p.mouse.click(width - 4, lower['y'] + lower['height'] + 12)
                expect(popup).to_be_hidden()
                expect(search).to_have_value('合成检索')
                self.assertEqual(boxes(), before)
                search.click()
                p.locator('[data-search-results-close]').click()
                expect(search).to_be_focused()
                expect(popup).to_be_hidden()

    def test_notice_retry_never_relabels_historical_data_as_today(self):
        p = self.page
        self.away(self.person, -9, -2)
        p.reload()
        expect(p.locator('[data-plan-overdue]')).to_be_visible()
        self.asof(self.day(-5))
        expect(p.locator('[data-cockpit-activity="overdue"] strong')).to_have_text('0')
        # Force a new revision while replaying an earlier view, then interrupt only the today request.
        self.person_row('T88', department=self.b)
        p.route('**/api/state?date=' + self.now, lambda route: route.fulfill(
            status=503, content_type='application/json', body='{"error":"合成临时失败"}'
        ), times=1)
        self.asof(self.day(-6))
        retry = p.locator('[data-plan-retry]')
        expect(retry).to_be_visible()
        expect(p.locator('[data-plan-overdue]')).to_have_count(0)
        retry.click()
        expect(p.locator('[data-plan-overdue]')).to_contain_text('1 人')
        expect(p.locator('[data-cockpit-activity="overdue"] strong')).to_have_text('0')
        expect(p.locator('#asof')).to_have_value(self.day(-6))


    def test_maintenance_from_resource_entries_matches_legacy_bookmarks(self):
        p = self.page
        p.locator('#nav a[href="#beds/workspace"]').click()
        p.locator('.bed-view-switch [data-go="beds/beds"]').click()
        p.locator('[data-go="beds/config?section=buildings"]').click()
        p.locator('#actions [data-new="buildings"]').click()
        self.field('name').fill('合成综合楼')
        self.field('floors').fill('10')
        self.submit()
        expect(p.locator('#list-table')).to_contain_text('合成综合楼')
        self.go('data/buildings')
        self.selected('病区与床位')
        expect(p.locator('#list-table')).to_contain_text('合成综合楼')

        p.locator('#nav a[href="#departments"]').click()
        p.locator('#department-directory-body [data-go="data/departments"]').click()
        p.locator('#actions [data-new="departments"]').click()
        self.field('name').fill('合成放射科')
        self.field('category').select_option(label='医技')
        self.submit()
        expect(p.locator('#list-table')).to_contain_text('合成放射科')
        p.locator('#nav a[href="#data"]').click()
        expect(p.locator('[data-import="people"]')).to_be_visible()
        expect(p.locator('#actions [data-new]')).to_have_count(0)
        self.go('data/departments')
        self.selected('科室管理')
        expect(p.locator('#list-table')).to_contain_text('合成放射科')

    def test_startup_retry_restores_bookmarked_view(self):
        p = self.page
        self.go('beds/workspace')
        p.route('**/api/bootstrap', lambda route: route.fulfill(
            status=503, content_type='application/json', body='{"error":"合成临时失败"}'
        ), times=1)
        p.reload()
        expect(p.locator('[data-retry-startup]')).to_be_visible()
        expect(p.locator('#nav')).to_be_hidden()
        p.locator('[data-retry-startup]').click()
        expect(p.locator('.ward-workspace')).to_be_visible()
        self.selected('病区与床位')
        expect(p.locator('#actions [data-new]')).to_have_count(0)



class WorkbenchLock(unittest.TestCase):
    setUpClass = classmethod(idle.IdleSessionBrowser.setUpClass.__func__)
    tearDownClass = classmethod(idle.IdleSessionBrowser.tearDownClass.__func__)
    setUp = idle.IdleSessionBrowser.setUp
    tearDown = idle.IdleSessionBrowser.tearDown
    advance = idle.IdleSessionBrowser.advance
    continue_session = idle.IdleSessionBrowser.continue_session
    expect_lock = idle.IdleSessionBrowser.expect_lock
    deny_browser_dialogs = idle.IdleSessionBrowser.deny_browser_dialogs

    def test_department_editor_keeps_draft_on_continue_and_discards_on_lock(self):
        p = self.page

        def open_editor():
            p.locator('#nav a[href="#departments"]').click()
            p.locator('#department-directory-body [data-go="data/departments"]').click()
            expect(p.locator('#nav a.active')).to_have_text(['科室管理'])
            p.locator('#actions [data-new="departments"]').click()
            return p.locator('#editor [name="name"]')

        draft = open_editor()
        draft.fill('合成未保存科室')
        self.advance(28 * 60 + 2)
        expect(p.locator('#editor #session-warning')).to_be_visible()
        expect(draft).to_be_focused()
        expect(draft).to_have_value('合成未保存科室')
        p.locator('#session-continue').focus()
        self.continue_session(lambda: p.keyboard.press('Enter'))
        expect(draft).to_have_value('合成未保存科室')
        expect(p.locator('#session-warning')).to_be_hidden()
        expect(draft).to_be_focused()
        dialogs = self.deny_browser_dialogs()
        self.advance(30 * 60 + 2)
        self.expect_lock()
        self.assertEqual(dialogs, [])
        expect(p.locator('#global-search, #nav, #today-notice')).to_have_count(0)
        expect(p.get_by_text('合成未保存科室')).to_have_count(0)
        login(p)
        expect(p.locator('#nav a.active')).to_have_text(['全院总览'])
        expect(open_editor()).to_have_value('')
