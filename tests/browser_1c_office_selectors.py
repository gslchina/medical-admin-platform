"""Office cards, list membership, and synthetic browser time share one selector."""
from pathlib import Path
import tempfile
import unittest

import browser_workflow as bw
from make_fixture_db import build
from phase0_support import fixed_clock, login, prepare_page, synthetic_server
from playwright.sync_api import expect


class OfficeSelectorBrowser(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        store, _ = build(Path(tmp) / 'office')
        self.enterContext(fixed_clock())
        _, self.url = self.enterContext(synthetic_server(store))
        context, self.page = prepare_page(self.browser, self.url)
        self.addCleanup(context.close)
        login(self.page)
        self.page.locator('#nav a[href="#office"]').click()
        expect(self.page.locator('.office-kpi')).to_have_count(4)

    def test_selector_counts_match_cards_and_list_ids(self):
        self.assertEqual(self.page.evaluate("typeof selectOfficeMetrics"), 'function')
        result = self.page.evaluate('''async () => {
            const view=await api('/api/office');
            const groups=selectOfficeMetrics(view.items,today(),view.completed_months);
            return groups;
        }''')
        groups = ['tasks', 'openCollections', 'week', 'completed']
        self.assertEqual([result[key]['count'] for key in groups], [5, 2, 4, 1])
        for key in groups:
            self.assertEqual(result[key]['count'], len(result[key]['ids']))
        for card, expected in zip(self.page.locator('.office-kpi strong').all(),
                                  ('5项', '2批', '4项', '1项')):
            expect(card).to_have_text(expected)
        task_ids = self.page.locator('#office-list .office-task [data-office-edit]').evaluate_all(
            'rows=>rows.map(row=>row.dataset.officeEdit)')
        self.assertCountEqual(task_ids, result['tasks']['ids'])
        expect(self.page.locator('time.office-overdue').first).to_be_visible()
        self.assertEqual(self.page.locator('time.office-overdue').count(), result['overdue']['count'])
        upcoming = self.page.locator('.office-agenda [data-office-edit]').evaluate_all(
            'rows=>rows.map(row=>row.dataset.officeEdit)')
        self.assertCountEqual(upcoming, result['recent']['ids'])
        self.page.locator('[data-office-month="1"]').click()
        expect(self.page.locator('.office-kpi strong').nth(3)).to_have_text('1项')
        self.page.locator('[data-office="recent"]').click()
        expect(self.page.locator('.office-month-head strong')).to_have_text('2026年11月')

        self.page.goto(self.url)
        date_field = self.page.locator('#asof')
        date_field.fill('2026-11-15')
        date_field.dispatch_event('change')
        expect(self.page.locator('#footer-date')).to_contain_text('2026-11-15')
        self.page.locator('#nav a[href="#office"]').click()
        self.assertEqual(self.page.evaluate('today()'), '2026-11-16')
        expect(self.page.locator('.office-kpi')).to_have_count(4)
        for card, expected in zip(self.page.locator('.office-kpi strong').all(),
                                  ('5项', '2批', '4项', '1项')):
            expect(card).to_have_text(expected)

    def test_selector_sunday_year_end_and_completion_facts(self):
        selector = '''() => {
            const items=[
              {id:'old',kind:'tasks',status:'进行中',date:'2026-12-20'},
              {id:'sun',kind:'tasks',status:'待处理',date:'2026-12-27'},
              {id:'mon',kind:'tasks',status:'进行中',date:'2026-12-28'},
              {id:'collection',kind:'collections',status:'待反馈',date:'2026-12-27'},
              {id:'meeting',kind:'meetings',status:'进行中',date:'2027-01-02'},
              {id:'after',kind:'meetings',status:'待处理',date:'2027-01-03'},
              {id:'missing',kind:'tasks',status:'已完成',date:'2026-12-01'},
              ...['tasks','collections','meetings','docs','records','collab'].map(
                  kind=>({id:'closed-'+kind,kind,status:'已完成',date:'2026-12-01',
                          completed_at:'2027-01-01T00:15:00+14:00'}))
            ];
            const months=Object.fromEntries(items.filter(i=>i.id.startsWith('closed-')).map(i=>[i.id,'2026-12']));
            months.missing=null;
            return {
              sunday:selectOfficeMetrics(items,'2026-12-27',months),
              january:selectOfficeMetrics(items,'2027-01-01',months),
              empty:selectOfficeMetrics([],'2027-01-01',{}),
            };
        }'''
        result = self.page.evaluate(selector)
        sunday = result['sunday']
        self.assertEqual(sunday['tasks']['ids'], ['old', 'sun', 'mon'])
        self.assertEqual(sunday['openCollections']['ids'], ['collection'])
        self.assertEqual([row['id'] for row in sunday['collections']], ['collection', 'closed-collections'])
        self.assertEqual(sunday['week']['ids'], ['sun', 'collection'])
        self.assertEqual(sunday['overdue']['ids'], ['old'])
        self.assertEqual(sunday['recent']['ids'], ['sun', 'mon', 'collection', 'meeting'])
        self.assertEqual(sunday['completed']['ids'],
                         ['closed-tasks', 'closed-collections', 'closed-meetings',
                          'closed-docs', 'closed-records', 'closed-collab'])
        self.assertEqual(result['january']['completed']['ids'], [])
        self.assertEqual(result['empty']['tasks'], {'count': 0, 'ids': [], 'rows': []})
