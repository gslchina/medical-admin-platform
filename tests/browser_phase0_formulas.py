"""Golden assertions against actual DOM and real click results, fixed +08 clock."""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from playwright.sync_api import sync_playwright, expect
from make_fixture_db import build
from phase0_support import fixed_clock, synthetic_server, prepare_page, login, ready, NOW

class GoldenBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.browser=cls.pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM_PATH'))
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.pw.stop()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store,self.ids=build(Path(self.temp.name)/'browser')
        self.enterContext(fixed_clock())
        self.server,self.url=self.enterContext(synthetic_server(self.store))
        self.context,self.page=prepare_page(self.browser,self.url)
        self.addCleanup(self.context.close);login(self.page);ready(self.page)
    def office(self):
        self.page.locator('#nav a[href="#office"]').click()
        expect(self.page.locator('.office-kpi')).to_have_count(4)
    def person_ids(self,selector='#utility [data-detail="people"]'):
        return set(self.page.locator(selector).evaluate_all('(es)=>es.map(e=>e.dataset.id)'))
    def test_A04_composition_percentages(self):
        expect(self.page.locator('.composition-bar')).to_have_attribute('aria-label','医生 6 人，占 66.7%；医技 3 人，占 33.3%')
        self.assertEqual(self.page.evaluate('new Date().getTimezoneOffset()'),-480)
        self.assertEqual(self.page.evaluate('new Date().getHours()'),12)
    @unittest.expectedFailure
    def test_A03_A04_D6_category_click_lists_exist(self):
        """DISCREPANCIES D6: composition values do not open category lists."""
        for category in ['医生','医技']:
            self.assertEqual(self.page.locator('.composition-card').get_by_role('button',name=category,exact=True).count(),1)
    def test_A08_all_rotating_count_list(self):
        self.page.goto(self.url+'/#rotations/current')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)
        self.assertEqual(self.page.evaluate('state.stats.rotating'),2)
        self.assertEqual(set(self.page.locator('#list-table tbody [data-edit="people"]').evaluate_all('(es)=>es.map(e=>e.dataset.id)')),{self.ids['p5'],self.ids['p6']})
    def test_A01_A07_main_count_click_lists(self):
        for target,count,expected in [('data/people/active',9,{'p'+str(i) for i in range(1,10)}),
                                      ('data/people/on-duty',6,{'p2','p3','p5','p7','p8','p9'})]:
            self.page.goto(self.url);expect(self.page.locator('.workspace-stats')).to_be_visible()
            button=self.page.locator(f'.workspace-stats [data-go="{target}"]')
            expect(button.locator('strong')).to_contain_text(str(count))
            button.click();expect(self.page.locator('#list-table tbody tr')).to_have_count(count)
            self.assertEqual(set(self.page.locator('#list-table tbody [data-edit="people"]').evaluate_all('(es)=>es.map(e=>e.dataset.id)')),{self.ids[k] for k in expected})
    def test_A02_rehired_count_click_list(self):
        expect(self.page.locator('[data-cockpit-rehired] strong')).to_have_text('1')
        self.page.locator('[data-cockpit-rehired]').click()
        self.assertEqual(self.person_ids(),{self.ids['p2']})
    def test_A11_enabled_department_count_click_list(self):
        button=self.page.locator('.workspace-stats [data-go="departments/active"]')
        expect(button.locator('strong')).to_contain_text('2')
        button.click();expect(self.page.locator('#list-table tbody tr')).to_have_count(2)
        self.assertEqual(set(self.page.locator('#list-table tbody [data-edit="departments"]').evaluate_all('(es)=>es.map(e=>e.dataset.id)')),{self.ids['a'],self.ids['b']})
    def test_A12_department_counts_click_lists(self):
        self.page.locator('[data-cockpit-mode="table"]').click()
        expected={'all':{'p1','p2','p4','p5','p6','p9'},'on_duty':{'p2','p5','p9'},'off_duty':{'p1','p4','p6'}}
        for mode,keys in expected.items():
            button=self.page.locator(f'[data-overview-people="{mode}"][data-department="{self.ids["a"]}"]').first
            expect(button).to_contain_text(str(len(keys)))
            button.click()
            self.assertEqual(self.person_ids(),{self.ids[k] for k in keys})
            self.page.locator('#utility [data-close]').click()
    def test_A13_D6_study_backend_count_and_ids(self):
        """DIFF-D6 closed: no UI entry required; backend study scope remains."""
        view=self.store.view('2026-11-16')
        department=next(d for d in view['data']['departments'] if d['id']==self.ids['a'])
        self.assertEqual(department['study_count'],1)
        self.assertEqual(set(department['study_person_ids']),{self.ids['p1']})
    def test_A06_away_count_click_list(self):
        self.page.locator('[data-show-off-duty]').click()
        self.assertEqual(self.person_ids('#away-people [data-detail="people"]'),{self.ids[k] for k in ['p1','p4','p6']})
        expect(self.page.locator('[data-away-kind=""]')).to_contain_text('3')
    def test_A09_on_duty_rotation_count_click_list(self):
        self.page.locator('[data-show-on-duty-rotations]').click()
        self.assertEqual(self.person_ids('#on-duty-rotation-list [data-detail="people"]'),{self.ids['p5']})
        expect(self.page.locator('.personnel-summary-intro')).to_contain_text('共 1 人')
    def test_A19_A20_grades_count_denominator_and_click(self):
        expect(self.page.locator('.cockpit-grade-card .dashboard-card-header .dashboard-count')).to_have_text('7人')
        for grade,count,percentage in [('正高',2,'28.6%'),('副高',1,'14.3%'),('中级',2,'28.6%'),('初级',1,'14.3%'),('未定级',1,'14.3%')]:
            button=self.page.locator(f'[data-cockpit-grade="{grade}"]')
            expect(button.locator('.dashboard-count')).to_have_text(str(count)+'人')
            expect(button).to_contain_text(percentage)
        self.page.locator('[data-cockpit-grade="正高"]').click()
        self.assertEqual(self.person_ids(),{self.ids['p1'],self.ids['p9']})
    def test_A18_D1_bed_full_list_and_denominator(self):
        """DISCREPANCIES D1: assert spec, never bless current disabled total."""
        expect(self.page.locator('.cockpit-bed-card .dashboard-card-header .dashboard-count')).to_have_text('12张',timeout=1000)
    def test_A18_D1_full_list_sum(self):
        """DISCREPANCIES D1: independently check list, not hidden behind total."""
        counts=self.page.locator('.bed-resource-count').all_text_contents()
        self.assertEqual(sum(int(n) for n in counts),12)
    def test_A17_D1_bed_share_denominator(self):
        """DISCREPANCIES D1: A has 6/12=50.0%, independently of total check."""
        row=self.page.locator('.bed-resource-table tbody tr').filter(has=self.page.locator(f'.bed-resource-name[data-department="{self.ids["a"]}"]'))
        expect(row.locator('td').nth(2)).to_have_text('50.0%',timeout=1000)
    def test_empty_frontend_zero_percentages(self):
        empty,_=build(Path(self.temp.name)/'empty',empty=True)
        self.server.store=empty
        self.page.reload()
        expect(self.page.locator('.composition-bar')).to_have_attribute('aria-label','医生 0 人，占 0.0%；医技 0 人，占 0.0%')
        expect(self.page.locator('.cockpit-grade-card .dashboard-card-header .dashboard-count')).to_have_text('0人')
        self.assertEqual(self.page.locator('.grade-percentage').all_text_contents(),['0.0%']*5)
        text=self.page.locator('#content').inner_text()
        self.assertNotIn('NaN',text);self.assertNotIn('Infinity',text)
    def test_A23_rotation_ending_count_click_list(self):
        expect(self.page.locator('[data-cockpit-ending] .dashboard-count')).to_have_text('2人')
        self.page.locator('[data-cockpit-ending]').click()
        self.assertEqual(self.person_ids(),{self.ids['p5'],self.ids['p6']})
    def test_A21_A22_returning_counts_click_unique_people(self):
        for mode,keys in [('returning',{'p1','p6'}),('overdue',{'p4'})]:
            self.page.goto(self.url);expect(self.page.locator('[data-cockpit-activity]')).to_have_count(2)
            button=self.page.locator(f'[data-cockpit-activity="{mode}"]')
            expect(button.locator('.dashboard-count')).to_have_text(str(len(keys))+'人')
            button.click();expect(self.page.locator('#list-table')).to_be_visible()
            ids=set(self.page.locator('#list-table tbody [data-detail="people"]').evaluate_all('(es)=>es.map(e=>e.dataset.id)'))
            self.assertEqual(ids,{self.ids[k] for k in keys})
    def test_A19_A20_D4_unknown_legacy_grade_is_missing(self):
        """DISCREPANCIES D4: old unrecognized grades belong to missing, not G."""
        with self.store.connect() as c:
            row=c.execute("SELECT seq,payload FROM versions WHERE entity='people' AND id=?",(self.ids['p1'],)).fetchone()
            data=json.loads(row['payload']);data['grade']='合成未知旧职称'
            c.execute('UPDATE versions SET payload=? WHERE seq=?',(json.dumps(data,ensure_ascii=False),row['seq']))
        self.page.reload()
        expect(self.page.locator('.cockpit-grade-card .dashboard-card-header .dashboard-count')).to_have_text('6人',timeout=1000)
    def test_A24_A27_office_kpi_and_tasks_list(self):
        self.office()
        expect(self.page.locator('.office-kpi strong')).to_have_text(['9项', '4项', '2项', '1项'])
        ids=set(self.page.locator('#office-list .office-task [data-office-edit]').evaluate_all(
            '(es)=>es.map(e=>e.dataset.officeEdit)'))
        self.assertEqual(ids, {'O-overdue', 'O-today', 'O-weekend', 'O-nextweek', 'O-boundaryYear',
                               'O-collectionA', 'O-collectionB', 'O-meeting', 'O-boundarySunday'})
    def test_A28_due_today_not_overdue(self):
        self.office()
        overdue=self.page.locator('.office-task').filter(has=self.page.locator('[data-office-edit="O-overdue"]'))
        expect(overdue.locator('.office-overdue')).to_have_count(1)
        today=self.page.locator('.office-task').filter(has=self.page.locator('[data-office-edit="O-today"]'))
        expect(today.locator('.office-overdue')).to_have_count(0)
    @unittest.expectedFailure
    def test_A29_D2_collection_overdue_metric_and_click_list(self):
        """DISCREPANCIES D2: no collection-overdue KPI/list entry exists yet."""
        self.office()
        metric=self.page.get_by_role('button',name='催收逾期',exact=True)
        self.assertEqual(metric.count(),1,'D2 missing overdue collection metric and list entry')
        metric.click()
        self.assertEqual(set(self.page.locator('[data-office-edit]').evaluate_all('(es)=>es.map(e=>e.dataset.officeEdit)')),{'O-collectionA'})
    def test_A30_A32_dynamic_receipt_lists(self):
        self.office()
        for project,n,r,received in [('O-collectionA',3,1,{self.ids['a']}),('O-collectionB',1,0,set())]:
            row=self.page.locator('#office-list .office-task').filter(
                has=self.page.locator(f'[data-office-edit="{project}"]'))
            expect(row.locator('.office-progress')).to_contain_text(f'已收 {r} / {n} 科')
            expect(row.locator('[data-office-receive]')).to_have_count(n)
            self.assertEqual(set(row.locator('[data-office-receive][aria-pressed=true]').evaluate_all(
                '(es)=>es.map(e=>e.dataset.officeReceive)')), received)
            expect(row.locator('[data-office-receive][aria-pressed=false]')).to_have_count(n-r)
            expect(row.locator('.office-progress progress')).to_have_attribute('max',str(n))
            expect(row.locator('.office-progress progress')).to_have_attribute('value',str(r))
    def test_A31_D5_old_received_ignores_non_target(self):
        """A legacy receipt without a matching target does not count."""
        with self.store.connect() as c:
            row=c.execute('SELECT payload FROM office_items WHERE id=?',('O-collectionA',)).fetchone()
            data=json.loads(row['payload']);data['received']['non-target']='2026-11-15T12:00:00'
            c.execute('UPDATE office_items SET payload=? WHERE id=?',(json.dumps(data,ensure_ascii=False),'O-collectionA'))
        self.office()
        row=self.page.locator('#office-list .office-task').filter(
            has=self.page.locator('[data-office-edit="O-collectionA"]'))
        expect(row.locator('.office-progress')).to_contain_text('已收 1 / 3 科', timeout=1000)
    def test_A33_calendar_week_day_and_back(self):
        self.office()
        expected={'O-today','O-weekend','O-collectionB','O-meeting'}
        self.assertEqual(set(self.page.locator('.office-agenda [data-office-edit]').evaluate_all('(es)=>es.map(e=>e.dataset.officeEdit)')),expected)
        self.page.locator('[data-office-day="2026-11-16"]').click()
        self.assertEqual(set(self.page.locator('.office-agenda [data-office-edit]').evaluate_all('(es)=>es.map(e=>e.dataset.officeEdit)')),{'O-today','O-collectionB'})
        self.page.locator('[data-office="recent"]').click()
        self.assertEqual(set(self.page.locator('.office-agenda [data-office-edit]').evaluate_all('(es)=>es.map(e=>e.dataset.officeEdit)')),expected)
    def test_A26_A27_A33_sunday_month_and_year_boundaries(self):
        for day,week,month,agenda in [
            ('2026-12-27',1,1,{'O-boundarySunday','O-yearDone','O-boundaryYear','O-janDone'}),
            ('2027-01-01',1,1,{'O-boundaryYear','O-janDone'}),
        ]:
            clock=datetime.fromisoformat(day+'T12:00:00+08:00')
            with fixed_clock(clock):
                self.page.clock.set_fixed_time(clock)
                self.page.goto(self.url+'/#office');self.page.reload()
                expect(self.page.locator('.office-kpi')).to_have_count(4)
                expect(self.page.locator('.office-kpi').nth(1).locator('strong')).to_have_text(str(week)+'项')
                expect(self.page.locator('.office-kpi').nth(3).locator('strong')).to_have_text(str(month)+'项')
                self.assertEqual(set(self.page.locator('.office-agenda [data-office-edit]').evaluate_all(
                    '(es)=>es.map(e=>e.dataset.officeEdit)')), agenda)
    def test_A34_attachment_count_click_versions(self):
        self.office()
        detail=self.page.locator('.office-task').filter(has=self.page.locator('[data-office-edit="O-today"]'))
        detail.locator('summary').click()
        expect(detail.locator('[data-office-files]')).to_contain_text('(2)')
        detail.locator('[data-office-files]').click()
        expect(self.page.locator('.office-file-row')).to_have_count(2)
        expect(self.page.locator('.office-file-row').first).to_contain_text('合成通知.txt')
        self.assertEqual(len(set(self.page.locator('[data-office-file-delete]').evaluate_all('(es)=>es.map(e=>e.dataset.officeFileDelete)'))),2)
    def test_D3_office_kpi_click_lists_exist(self):
        """Each office KPI opens the corresponding list."""
        self.office()
        self.assertEqual(self.page.locator('.office-kpi button,.office-kpi a').count(),4,'D3 missing KPI click lists')
