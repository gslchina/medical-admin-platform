"""Office cards and list membership consume the same dated API snapshot."""
from datetime import datetime
from pathlib import Path
import tempfile
import unittest

import browser_workflow as bw
from make_fixture_db import build
from medical_admin.office import Office
from phase0_support import fixed_clock, login, prepare_page, synthetic_server
from playwright.sync_api import expect


class OfficeSelectorBrowser(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)

    def setUp(self):
        self.sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        store, _ = build(self.sandbox / 'office')
        self.enterContext(fixed_clock())
        self.server, self.url = self.enterContext(synthetic_server(store))
        context, self.page = prepare_page(self.browser, self.url)
        self.addCleanup(context.close)
        login(self.page)
        self.page.locator('#nav a[href="#office"]').click()
        expect(self.page.locator('.office-kpi')).to_have_count(4)

    def metrics(self):
        return self.page.evaluate("async () => (await api('/api/office/work-items')).kpis")

    def test_selector_counts_match_cards_and_list_ids(self):
        result = self.metrics()
        overdue = self.page.locator('#office-list .office-task').filter(
            has=self.page.locator('[data-office-edit="O-overdue"]'))
        expect(overdue.locator('time.office-overdue')).to_be_visible()
        upcoming = self.page.locator('.office-agenda [data-office-edit]').evaluate_all(
            'rows=>rows.map(row=>row.dataset.officeEdit)')
        self.assertCountEqual(upcoming, ['O-today', 'O-weekend', 'O-collectionB', 'O-meeting'])
        self.page.locator('[data-office-month="1"]').click()
        expect(self.page.locator('.office-kpi strong').nth(3)).to_have_text('1项')
        self.page.locator('[data-office="recent"]').click()
        expect(self.page.locator('.office-month-head strong')).to_have_text('2026年11月')

        groups = {
            'pending': {'O-overdue', 'O-today', 'O-weekend', 'O-nextweek', 'O-boundaryYear',
                        'O-collectionA', 'O-collectionB', 'O-meeting', 'O-boundarySunday'},
            'due_this_week': {'O-today', 'O-weekend', 'O-collectionB', 'O-meeting'},
            'overdue': {'O-overdue', 'O-collectionA'},
            'completed_this_month': {'O-done'},
        }
        rows = self.page.locator('#office-list .office-task')
        cards = self.page.locator('.office-kpi')
        for index, (key, expected) in enumerate(groups.items()):
            with self.subTest(metric=key):
                self.assertCountEqual(result[key]['ids'], expected)
                self.assertEqual(result[key]['count'], len(expected))
                card = cards.nth(index)
                expect(card.locator('strong')).to_have_text(f'{len(expected)}项')
                card.get_by_role('button').click()
                expect(rows).to_have_count(len(expected))
                shown = rows.locator('[data-office-edit]').evaluate_all(
                    'rows=>rows.map(row=>row.dataset.officeEdit)')
                self.assertEqual(set(shown), expected)

        self.page.goto(self.url)
        date_field = self.page.locator('#asof')
        date_field.fill('2026-11-15')
        date_field.dispatch_event('change')
        expect(self.page.locator('#footer-date')).to_contain_text('2026-11-15')
        self.page.locator('#nav a[href="#office"]').click()
        self.assertEqual(self.page.evaluate('today()'), '2026-11-16')
        expect(self.page.locator('.office-kpi strong')).to_have_text(['9项', '4项', '2项', '1项'])

    def test_selector_sunday_year_end_and_completion_facts(self):
        store, _ = build(self.sandbox / 'boundary', empty=True)
        self.server.store = store
        self.assertEqual(self.metrics()['pending'], {'count': 0, 'ids': []})
        targets = store.apply([
            dict(entity='departments', effective='2026-01-01',
                 data=dict(name=name, category='临床', status='启用'))
            for name in ('合成年界内科', '合成年界外科')
        ])['ids']

        def item(key, kind, day, **extras):
            return dict(id=key, title='合成年界 ' + key, kind=kind, date=day,
                        status='待处理', priority='中') | extras

        kinds = ('tasks', 'collections', 'meetings', 'docs', 'records', 'collab')
        closed = [item('closed-' + kind, kind, '2026-12-01', status='已完成',
                       completed_at='2027-01-01T00:15:00+14:00',
                       targets=targets if kind == 'collections' else [],
                       value='1' if kind == 'records' else '') for kind in kinds]
        rows = [
            item('old', 'tasks', '2026-12-20'), item('sun', 'tasks', '2026-12-27'),
            item('mon', 'tasks', '2026-12-28'),
            item('collection', 'collections', '2026-12-27', targets=targets),
            item('meeting', 'meetings', '2027-01-02'), item('after', 'meetings', '2027-01-03'),
            item('target-task', 'tasks', '2026-12-29', targets=targets[:1]),
            item('legacy-document', 'docs', '2026-12-27'),
            item('missing', 'tasks', '2026-12-01', status='已完成'),
            *closed,
        ]
        ledger = Office(store)
        ledger.change(dict(action='import', revision=ledger.read()['revision'],
                           backup=dict(version=1, items=rows)))

        checks = (
            ('2026-12-27', {'sun', 'collection', 'legacy-document'},
             {'closed-' + kind for kind in kinds},
             {'sun', 'mon', 'collection', 'meeting', 'target-task', 'legacy-document'}, {'old'}),
            ('2027-01-01', {'mon', 'target-task', 'meeting', 'after'}, set(), {'meeting', 'after'},
             {'old', 'sun', 'mon', 'collection', 'target-task', 'legacy-document'}),
        )
        for day, week, completed, agenda, overdue in checks:
            with self.subTest(day=day):
                clock = datetime.fromisoformat(day + 'T12:00:00+08:00')
                with fixed_clock(clock):
                    self.page.clock.set_fixed_time(clock)
                    self.page.reload()
                    expect(self.page.locator('.office-kpi strong')).to_have_text(
                        ['8项', f'{len(week)}项', f'{len(overdue)}项', f'{len(completed)}项'])
                    result = self.metrics()
                    self.assertEqual(set(result['due_this_week']['ids']), week)
                    self.assertEqual(set(result['completed_this_month']['ids']), completed)
                    self.assertEqual(set(result['overdue']['ids']), overdue)
                    shown = self.page.locator('.office-agenda [data-office-edit]').evaluate_all(
                        'rows=>rows.map(row=>row.dataset.officeEdit)')
                    self.assertEqual(set(shown), agenda)
