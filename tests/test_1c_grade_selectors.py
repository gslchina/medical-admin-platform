"""Dated synthetic personnel, dashboard drills and department Excel totals."""
from io import BytesIO
import json
from pathlib import Path
import unittest

from openpyxl import load_workbook
from playwright.sync_api import expect

import browser_phase0_formulas as golden
from medical_admin.excel import report


class GradeSelectors(unittest.TestCase):
    setUpClass = classmethod(golden.GoldenBrowser.setUpClass.__func__)
    tearDownClass = classmethod(golden.GoldenBrowser.tearDownClass.__func__)
    setUp = golden.GoldenBrowser.setUp
    person_ids = golden.GoldenBrowser.person_ids

    def seed_legacy_grade(self):
        with self.store.connect() as conn:
            row = conn.execute("SELECT seq, payload FROM versions WHERE entity='people' AND id=?",
                               (self.ids['p1'],)).fetchone()
            payload = json.loads(row['payload'])
            payload['grade'] = '主任医师'
            conn.execute('UPDATE versions SET payload=? WHERE seq=?',
                         (json.dumps(payload, ensure_ascii=False), row['seq']))
        self.page.reload()

    def test_counts_and_clicks_use_the_five_buckets(self):
        self.seed_legacy_grade()
        # p2 is a rehired technician. p5 has a registered 未定级.
        expected = {'正高': ['p9'], '副高': ['p2'], '中级': ['p3', 'p8'],
                    '初级': ['p4'], '未定级': ['p5']}
        card = self.page.locator('.cockpit-grade-card')
        expect(card.locator('.dashboard-card-header .dashboard-count')).to_have_text('6人')
        expect(card.locator('.grade-missing')).to_have_text('另 3 人未录入职称。')
        total = 0
        for grade, keys in expected.items():
            with self.subTest(grade=grade):
                button = card.locator(f'[data-cockpit-grade="{grade}"]')
                count = int(button.locator('strong').inner_text())
                self.assertEqual(count, len(keys))
                total += count
                expect(button.locator('.grade-percentage')).to_have_text(f'{100 * count / 6:.1f}%')
                button.click()
                self.assertEqual(self.person_ids(), {self.ids[key] for key in keys})
                self.page.locator('#utility [data-close]').click()
        expect(card.locator('.dashboard-card-header .dashboard-count')).to_have_text(f'{total}人')
        self.assertEqual(self.store.history('people', self.ids['p1'])[0]['payload']['grade'], '主任医师')

    def test_parent_child_chart_and_excel_counts(self):
        self.seed_legacy_grade()
        workbook = load_workbook(BytesIO(report(self.store.view('2026-11-16'), 'departments')), read_only=True)
        self.addCleanup(workbook.close)
        sheet = workbook.active
        rows = {row[0]: row for row in sheet.iter_rows(min_row=3, values_only=True)}
        self.page.locator('[data-cockpit-mode="grades"]').click()
        self.page.locator(f'[data-cockpit-expand="{self.ids["a"]}"]').click()
        for key, name, counts in [('a', '合成内科', (1, 1, 0, 1, 1, 2)),
                                   ('child', '合成内科二级组', (0, 1, 0, 0, 1, 0))]:
            with self.subTest(scope=key):
                row = rows[name]
                self.assertEqual(row[6:12], counts)
                self.assertEqual(row[3], sum(counts))
                bar = self.page.locator(f'[data-cockpit-select="{self.ids[key]}"]')
                expect(bar.locator('.cockpit-chart-value')).to_have_text(str(sum(counts[:5]))+'人')
                self.assertEqual(bar.locator('.sr-only').all_text_contents(),
                                 [f'{g} {n}' for g, n in zip(('正高','副高','中级','初级','未定级'), counts[:5])])

    def test_empty_denominator_has_no_members_or_percentages_above_zero(self):
        self.server.store, _ = golden.build(Path(self.temp.name) / 'empty', empty=True)
        self.page.reload()
        card = self.page.locator('.cockpit-grade-card')
        expect(card.locator('.dashboard-card-header .dashboard-count')).to_have_text('0人')
        self.assertEqual(card.locator('.grade-percentage').all_text_contents(), ['0.0%'] * 5)
        card.locator('[data-cockpit-grade="未定级"]').click()
        self.assertEqual(self.person_ids(), set())
