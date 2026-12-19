"""Department and ward scopes stay visible along a read-only drilldown."""
import unittest

from playwright.sync_api import expect
import browser_workflow


class ResourcePaths(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof
    record = browser_workflow.WorkflowBrowser.record

    def go(self, route):
        self.page.evaluate('route=>location.hash=route',route)

    def ward(self, name, mode='数量台账'):
        return self.save('wards',dict(name=name,building='模拟住院楼',floor='3层',
                                      count_mode=mode,status='启用'),self.old)

    def test_expanded_rows_share_one_scale_and_keep_full_department_names(self):
        name='模拟多学科联合诊疗及功能评定组'
        child=self.save('departments',dict(name=name,category='临床',status='启用',parent=self.a),self.old)
        self.page.reload()
        self.page.locator(f'[data-cockpit-expand="{self.a}"]').press('Enter')
        for mode in ('staff','grades','beds'):
            self.page.locator(f'[data-cockpit-mode="{mode}"]').click()
            row=self.page.locator(f'[data-cockpit-select="{child}"]')
            for width in (1920,1440,1280,1024,512):
                self.page.set_viewport_size(dict(width=width,height=950))
                track=row.locator('.cockpit-track').bounding_box()
                axis=self.page.locator('.cockpit-axis > div').bounding_box()
                parent=self.page.locator(f'[data-cockpit-select="{self.a}"] .cockpit-track').bounding_box()
                for coord in ('x','width'):
                    self.assertAlmostEqual(axis[coord],track[coord],delta=1)
                    self.assertAlmostEqual(parent[coord],track[coord],delta=1)
            self.assertIn(name,row.get_attribute('aria-label'))
            expect(row.locator('.cockpit-chart-name')).to_have_attribute('title',name)
            row.focus()
            self.assertTrue(row.locator('.cockpit-chart-name').evaluate('e=>e.scrollWidth<=e.clientWidth+1'))

    def test_overview_four_digit_numbers_stay_with_units_and_ranks_share_a_size(self):
        self.store.apply([dict(entity='people',effective=self.old,
            data=dict(name=f'模拟压力{i}',employee_no=f'PX{i:04}',category='医生',
                      department=self.a,status='在职',grade='中级' if i<1010 else '初级')) for i in range(1012)])
        ward=self.ward('合成压力病区')
        self.save('allocations',dict(ward=ward,department=self.a,count=1206),self.old)
        self.save('settings',dict(name='合成核定床位',approved_beds=1350),self.old)
        self.page.reload()
        expect(self.page.locator('.approved-number')).to_have_text('1350')
        for width in (1920,1440,1280,1201,1024):
            self.page.set_viewport_size(dict(width=width,height=950))
            geometry=self.page.evaluate("""()=>{
                const all=s=>[...document.querySelectorAll(s)],rect=e=>e.getBoundingClientRect();
                const tops=all('.metric-content > strong').map(e=>rect(e).top-rect(e.closest('.stat')).top);
                return {spread: Math.max(...tops)-Math.min(...tops),
                    fonts: [...new Set(all('.cockpit-grade-stat strong').map(e=>getComputedStyle(e).fontSize))],
                    split: all('.composition-total .dashboard-count,.cockpit-grade-stat .dashboard-count,.approved-value')
                        .filter(e=>rect(e.querySelector('small')).top >= rect(e.querySelector('strong')).bottom)
                        .map(e=>e.textContent),
                    overflow: all('.workspace-stats .stat,.metric-layout,.composition-total,.cockpit-grade-stat')
                        .filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.className)}
            }""")
            self.assertLessEqual(geometry['spread'],1,(width,geometry))
            self.assertEqual(len(geometry['fonts']),1,(width,geometry))
            self.assertEqual(geometry['split'],[],(width,geometry))
            self.assertEqual(geometry['overflow'],[],(width,geometry))
        expect(self.page.locator('.composition-ring')).to_contain_text('在职')
        expect(self.page.locator('.composition-duty-chart')).to_contain_text('在岗')

    def test_filter_marks_kept_context_enter_switches_and_maintenance_covers_more_departments(self):
        self.save('departments',dict(name='办公室',category='职能',status='启用'),self.old)
        self.save('departments',dict(name='历史科室',category='临床',status='停用'),self.old)
        self.page.reload()
        self.go('departments')
        self.page.locator(f'[data-workspace-department="{self.a}"]').click()
        search=self.page.locator('#department-search')
        edit=self.page.locator('.workspace-department-heading [data-edit=departments]')
        for value in ('外科','不匹配的名字'):
            search.fill(value)
            expect(self.page.locator('#workspace-title')).to_have_text('内科')
            expect(self.page.locator('#directory-context')).to_contain_text('仍在查看 内科',timeout=1100)
            expect(edit).to_contain_text('内科')
            expect(edit).to_have_attribute('data-id',self.a)
        search.press('Enter')
        expect(self.page.locator('#workspace-title')).to_have_text('内科')
        search.fill('外科')
        search.press('Enter')
        expect(self.page.locator('#workspace-title')).to_have_text('外科')
        expect(self.page.locator('#directory-context')).not_to_be_visible()
        expect(edit).to_have_attribute('data-id',self.b)
        self.page.locator('[data-go="departments/list"]').click()
        expect(self.page.locator('#content')).to_contain_text('业务科室列表')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)
        self.page.locator('#actions [data-go="data/departments"]').click()
        expect(self.page.locator('#content')).to_contain_text('停用')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(4)
        expect(self.page.locator('#list-table')).to_contain_text('办公室')

    def test_shared_ward_shows_both_owners_and_returns_to_exact_distribution(self):
        child=self.save('departments',dict(name='康复病组',category='临床',status='启用',parent=self.a),self.old)
        ward=self.ward('共同病区')
        for dept,number in [(self.a,3),(child,6)]:
            self.save('allocations',dict(ward=ward,department=dept,count=number),self.old)
        self.page.reload()
        self.go('departments')
        self.page.locator(f'[data-workspace-department="{self.a}"]').click()
        self.page.locator('.workspace-tabs [data-workspace-tab=beds]').click()
        expect(self.page.locator('#workspace-bed-total')).to_contain_text('9 张')
        titles=self.page.locator('.workspace-ward-title')
        expect(titles).to_have_count(2)
        expect(titles.filter(has_text='康复病组')).to_have_count(1,timeout=1000)
        origin=self.page.locator(f'[data-bed-maintain=allocations][data-department="{child}"]')
        origin.click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        expect(self.page.locator('#list-table')).to_contain_text('康复病组')
        self.page.locator('[data-return-department]').click()
        expect(origin).to_be_focused()

    def test_work_area_comparison_has_spacing_and_maintenance_scopes_the_right_ledger(self):
        first=self.ward('甲病区')
        second=self.ward('乙病区')
        self.save('allocations',dict(ward=first,department=self.a,count=1),self.old)
        self.save('allocations',dict(ward=second,department=self.a,count=9),self.old)
        self.save('beds',dict(ward=second,department=self.a,number='001'),self.old)
        self.page.reload()
        self.go('beds/workspace')
        self.page.locator(f'[data-ward-select="{second}"]').click()
        compare=self.page.locator('[data-ward-panel=hospital]')
        for width in (1920,1440,1280,1024,512):
            self.page.set_viewport_size(dict(width=width,height=940))
            self.assertGreaterEqual(compare.evaluate("""el=>
                document.querySelector('.ward-buildings').getBoundingClientRect().top-el.getBoundingClientRect().bottom"""),8)
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        self.page.set_viewport_size(dict(width=1024,height=900))
        compare.click()
        expect(self.page.locator('#ward-hospital')).to_contain_text('共 10 张')
        expect(self.page.locator('#content [data-edit],#content [data-new],#content [data-bed-maintain]')).to_have_count(0)
        self.page.locator('[data-ward-panel=ward]').click()
        self.page.locator('.bed-view-switch [data-go="beds/beds"]').click()
        scope=self.page.locator('#bed-maintenance-scope')
        expect(scope).to_contain_text('全部病区')
        expect(scope).to_contain_text('乙病区')
        scope.get_by_role('button',name='仅看乙病区数量台账').click()
        expect(self.page.locator('[data-tab=allocations]')).to_have_attribute('aria-pressed','true')
        expect(scope).to_contain_text('当前范围 · 乙病区')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        expect(self.page.locator('#list-table')).to_contain_text('9')
        self.page.locator('.bed-view-switch [data-go="beds/workspace"]').click()
        expect(self.page.locator('#ward-record-title')).to_have_text('乙病区')
        expect(self.page.locator('[data-ward-open]')).to_contain_text('9')
