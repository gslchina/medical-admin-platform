"""The API's dated projection must agree with the existing browser consumers."""
from pathlib import Path
import tempfile
import unittest

import browser_workflow as bw
from make_fixture_db import build
from phase0_support import fixed_clock, login, prepare_page, synthetic_server
from playwright.sync_api import expect


class MedicalMetricsBrowser(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.store, self.ids = build(Path(tmp) / 'fixture')
        self.enterContext(fixed_clock())
        self.server, self.url = self.enterContext(synthetic_server(self.store))
        context, self.page = prepare_page(self.browser, self.url)
        self.addCleanup(context.close)
        login(self.page)
        expect(self.page.locator('.cockpit-secondary')).to_be_visible()

    def check_selection(self, group, ids, count=None):
        self.assertCountEqual(group['ids'], ids)
        self.assertEqual(group['count'], len(set(ids)) if count is None else count)

    def test_projection_matches_existing_home_consumers(self):
        projection = self.page.evaluate('state.medical_metrics')
        self.assertIsNotNone(projection, 'state is missing the additive medical_metrics projection')
        self.assertEqual(projection, self.store.view('2026-11-16')['medical_metrics'])
        browser = self.page.evaluate('''() => {
            const live=items('people').filter(isEmployed);
            const ids=rows=>rows.map(row=>row.id);
            const voting=items('departments').filter(row=>row.status==='启用'&&isBusinessDepartment(row));
            return {
                employed:ids(live), rehired:ids(live.filter(p=>p.status==='退休返聘')),
                doctors:ids(live.filter(p=>p.category==='医生')),
                technicians:ids(live.filter(p=>p.category==='医技')),
                on_duty:ids(live.filter(p=>!p.off_duty)), off_duty:ids(live.filter(p=>p.off_duty)),
                rotating:ids(live.filter(p=>p.rotation_label==='轮转')),
                on_duty_rotating:ids(onDutyRotations()),
                roots:ids(voting.filter(d=>!d.parent)), children:ids(voting.filter(d=>d.parent)),
                department_rows:voting.map(d=>({
                    id:d.id, all:ids(departmentMembers(d.id)),
                    on_duty:ids(departmentMembers(d.id,'on_duty')),
                    off_duty:ids(departmentMembers(d.id,'off_duty')),
                    beds:departmentBedGroups(d.id).flatMap(g=>ids(g.beds)),
                    beds_count:departmentBedGroups(d.id).reduce((n,g)=>n+g.count,0)
                })),
                mobile:state.bed_summary.filter(g=>g.department===MOBILE).flatMap(g=>
                    ids(items('beds').filter(b=>b.ward===g.ward&&b.department===g.department)))
            };
        }''')
        people, departments, beds, plans = (projection[key] for key in ('people', 'departments', 'beds', 'plans'))
        for key in ('employed', 'rehired', 'doctors', 'technicians', 'on_duty', 'off_duty', 'rotating', 'on_duty_rotating'):
            self.check_selection(people[key], browser[key])
        self.assertEqual(people['composition'], dict(denominator=9, doctors=6, technicians=3))
        self.check_selection(departments['roots'], browser['roots'])
        self.check_selection(departments['children'], browser['children'])
        self.assertNotIn(self.ids['functional'], departments['roots']['ids'])
        for row in browser['department_rows']:
            group = departments['by_id'][row['id']]
            for key, browser_key in [('members', 'all'), ('on_duty', 'on_duty'), ('off_duty', 'off_duty')]:
                self.check_selection(group[key], row[browser_key])
            self.check_selection(group['beds'], row['beds'], row['beds_count'])
        self.assertIn(self.ids['p1'], departments['by_id'][self.ids['a']]['study']['ids'])
        self.assertNotIn(self.ids['p3'], people['off_duty']['ids'])
        self.assertEqual(beds['open']['count'], 12)
        self.assertEqual(beds['approved'], 10)
        self.check_selection(beds['mobile'], browser['mobile'], 2)
        self.assertEqual(beds['other'], {'count': 2})
        self.assertEqual(sum(departments['by_id'][i]['beds']['count'] for i in departments['roots']['ids'])
                         + beds['mobile']['count'] + beds['other']['count'], 12)
        self.assertNotIn(self.ids['disabled'], [group['ward'] for group in beds['groups']])
        for label in ('机动床位', '其他归属'):
            self.page.goto(self.url)
            self.page.get_by_role('button', name=f'查看{label}床位明细', exact=True).click()
            expect(self.page.locator('#bed-summary .summary-total')).to_contain_text('共 12 张')
        for mode in ('returning', 'overdue'):
            self.page.goto(self.url)
            self.page.locator(f'[data-cockpit-activity="{mode}"]').click()
            expect(self.page.locator('#activity-mode')).to_have_value(mode)
            rows = self.page.evaluate("items('activities').filter(a=>activityMatches(a,''))")
            self.check_selection(plans[mode], list({row['person'] for row in rows}))
            self.assertCountEqual(plans[mode]['activity_ids'], [row['id'] for row in rows])
        self.page.goto(self.url)
        self.page.locator('[data-cockpit-ending]').click()
        expect(self.page.locator('#utility')).to_be_visible()
        shown = self.page.locator('#utility [data-detail="rotations"]').evaluate_all('es=>es.map(e=>e.dataset.id)')
        self.assertCountEqual(plans['rotation_ending']['stage_ids'], shown)

    def test_existing_composition_rounding_and_zero_denominator(self):
        from medical_admin import metrics
        view = self.store.view('2026-11-16')
        snapshot = view['data']
        template = snapshot['people'][0]
        snapshot['people'] = [
            dict(template, id=f'boundary-{i}', category='医生' if i < 3 else '医技')
            for i in range(2000)
        ]
        projection = metrics.medical_metrics(snapshot, view['date'], view['bed_summary'])
        self.assertEqual(projection['people']['composition'], dict(denominator=2000, doctors=3, technicians=1997))
        self.page.evaluate('''people => {
            state.data.people=people;
            Object.assign(state.stats,{people:2000,doctors:3,technicians:1997});
            departmentWorkspace.render();
        }''', snapshot['people'])
        expect(self.page.locator('.composition-bar')).to_have_attribute(
            'aria-label', '医生 3 人，占 0.1%；医技 1997 人，占 99.8%')
        snapshot['people'] = []
        projection = metrics.medical_metrics(snapshot, view['date'], view['bed_summary'])
        self.assertEqual(projection['people']['composition'], dict(denominator=0, doctors=0, technicians=0))
        self.page.evaluate('''() => {
            state.data.people=[];
            Object.assign(state.stats,{people:0,doctors:0,technicians:0});
            departmentWorkspace.render();
        }''')
        expect(self.page.locator('.composition-bar')).to_have_attribute(
            'aria-label', '医生 0 人，占 0.0%；医技 0 人，占 0.0%')

    def test_year_boundary_and_functional_ancestor_on_same_date(self):
        store, _ = build(self.store.path.parent.parent / 'year-boundary', empty=True)
        effective = '2026-12-01'
        root, functional = store.apply([
            dict(entity='departments', effective=effective,
                 data=dict(name='合成临床科', category='临床', status='启用')),
            dict(entity='departments', effective=effective,
                 data=dict(name='合成功能科', category='职能', status='启用')),
        ])['ids']
        child, _ = store.apply([
            dict(entity='departments', effective=effective,
                 data=dict(name='合成临床下级', category='临床', parent=root, status='启用')),
            dict(entity='departments', effective=effective,
                 data=dict(name='合成功能下级', category='临床', parent=functional, status='启用')),
        ])['ids']
        returning, rotating = store.apply([
            dict(entity='people', effective=effective,
                 data=dict(employee_no='year-returning', name='合成返回', category='医生',
                           department=root, status='在职')),
            dict(entity='people', effective=effective,
                 data=dict(employee_no='year-rotating', name='合成轮转', category='医生',
                           department='__unassigned__', status='在职')),
        ])['ids']
        store.apply([
            dict(entity='activities', effective=effective, data=dict(
                person=returning, kind='培训', start=effective, end='2027-01-14',
                returned='', off_duty='脱岗', status='有效', destination='合成跨年安排',
            )),
            dict(entity='rotations', effective=effective, data=dict(
                person=rotating, department=root, start=effective, end='2027-01-14', status='有效',
            )),
        ])
        self.server.store = store
        self.page.reload()
        field = self.page.locator('#asof')
        field.fill('2026-12-15')
        field.dispatch_event('change')
        expect(self.page.locator('#footer-date')).to_contain_text('2026-12-15')
        projection = self.page.evaluate('state.medical_metrics')
        self.assertEqual(projection, store.view('2026-12-15')['medical_metrics'])
        self.check_selection(projection['departments']['children'], [child])
        self.check_selection(projection['plans']['returning'], [returning])
        self.check_selection(projection['plans']['rotation_ending'], [rotating])
        for selector in ('[data-cockpit-activity="returning"]', '[data-cockpit-ending]'):
            expect(self.page.locator(selector).locator('.dashboard-count')).to_have_text('1人')
