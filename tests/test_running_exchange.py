"""In-memory workbench running charts, including previously assigned six-item sheets."""
from io import BytesIO
import unittest

from openpyxl import load_workbook

from qc_portal import exchange, forms


def case(number, *, current=True):
    return dict(id=number, ref=f'{number:05d}', event='', dept='合成科室', inspector='合成质控员',
                month='2026-12', revision=1, stage='运行', title='合成任务', kind='running',
                due='2026-12-28', answers={}, settings='{"running80":true}' if current else '{}')


def save(book):
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


class RunningWorkbookTests(unittest.TestCase):
    def setUp(self):
        self.portal = forms.catalog()
        current = dict(forms.running_form(), legacy=self.portal['running'])
        self.catalog = dict(self.portal, running=current)
        self.deadline = next(f for f in current['fields'] if f['key'] == 't01')
        self.target = self.deadline['refs'][0]

    def test_before_upgrade_and_mixed_versions_keep_distinct_checklists(self):
        old = case(1, current=False)
        old['answers'] = {'asof': dict(status='pass', note='')}
        current = case(2)
        current['answers'] = {'1': dict(status='due', note=''), 't03': dict(status='na', note='')}
        for rows, catalog in (([old], self.portal), ([old, current], self.catalog)):
            raw = exchange.export(rows, catalog)
            parsed = exchange.parse(raw, self.catalog, include_assignment=True)
            self.assertEqual([r['running80'] for r in parsed], [r is current for r in rows])
            self.assertEqual([r['answers'] for r in parsed], [r['answers'] for r in rows])
        with self.assertRaises(ValueError):
            exchange.parse(raw, self.portal)

    def test_checklist_and_time_answers_roundtrip_with_a_single_issue(self):
        raw = exchange.export([case(1)], self.catalog)
        book = load_workbook(BytesIO(raw))
        self.addCleanup(book.close)
        overview, sheet = book.worksheets
        self.assertIn('80 条', overview['J7'].value)
        self.assertEqual(sheet.max_row, 113)
        self.assertIn('条号', sheet['H6'].value)
        self.assertFalse(sheet['H87'].protection.locked)
        self.assertIn(self.deadline['source'], sheet['F87'].value)
        self.assertIn(self.target, sheet['F87'].value)
        for address, choices in (('G7', list(self.catalog['running']['fields'][0]['choices'].values())),
                                 ('G87', list(self.deadline['choices'].values())),
                                 ('H87', self.deadline['refs'])):
            rule, = [v for v in sheet.data_validations.dataValidation if address in v]
            self.assertEqual(rule.formula1, '"' + ','.join(choices) + '"')
        for i in range(7, sheet.max_row + 1):
            sheet[f'G{i}'] = '符合'
        i = 6 + int(self.target)
        sheet[f'G{i}'], sheet[f'I{i}'] = '缺陷', '合成条款事实'
        sheet['G86'] = '未到期'
        sheet['G87'], sheet['H87'], sheet['I87'] = '超时完成', int(self.target), '合成超时'
        answers = exchange.parse(save(book), self.catalog)[0]['answers']
        self.assertEqual(answers['t01'], dict(status='late', note='合成超时', link=self.target))
        self.assertEqual(answers['80']['status'], 'due')
        result = forms.validate_running(answers, final=True)
        self.assertEqual(len(result['issues']), 1)
        self.assertEqual(result['grade'], '')
        row = dict(case(1), answers=result['answers'])
        raw = exchange.export([row], self.catalog)
        self.assertEqual(exchange.parse(raw, self.catalog)[0]['answers'], result['answers'])

    def test_reject_changed_version_deadlines_and_bad_links(self):
        raw = exchange.export([case(1)], self.catalog)
        book = load_workbook(BytesIO(raw))
        self.addCleanup(book.close)
        overview, sheet = book.worksheets
        for page, cell, value in (
            (overview, 'J7', '运行 · 运行病历'), (sheet, 'F87', '替换时限依据'),
            (sheet, 'J87', 't02'), (sheet, 'G87', '缺陷'), (sheet, 'G7', '超时完成'),
        ):
            with self.subTest(cell=cell):
                original = page[cell].value
                page[cell] = value
                with self.assertRaises(ValueError):
                    exchange.parse(save(book), self.catalog)
                page[cell] = original
        for status, link in (('超时完成', 999), ('未到期', int(self.target)), ('逾期未见', 1.5)):
            with self.subTest(status=status, link=link):
                sheet['G87'], sheet['H87'] = status, link
                with self.assertRaises(ValueError):
                    exchange.parse(save(book), self.catalog)

    def test_report_keeps_linked_deadlines_with_their_issue_and_excludes_grades(self):
        findings = {self.target: dict(status='fail', note='不导出原文'),
                    't01': dict(status='late', link=self.target, note='不导出原文'),
                    't02': dict(status='missing', note='不导出原文'),
                    't03': dict(status='due', note='')}
        rows = [dict(case(i), mode='monthly', task=i, grade='', state=state, running80=True,
                     result=dict(answers=findings)) for i, state in enumerate(('closed', 'submitted'), 1)]
        rows.append(dict(case(3, current=False), mode='monthly', task=3, grade='', state='closed',
                         running80=False, result=dict(answers={'first': dict(status='fail')})))
        book = load_workbook(BytesIO(exchange.summary(rows, self.catalog)))
        self.addCleanup(book.close)
        progress, grades, issues = book.worksheets
        self.assertEqual([progress[f'L{n}'].value for n in (7, 8, 9)], [2, 0, 1])
        self.assertEqual([grades[f'{c}7'].value for c in 'GHI'], [None] * 3)
        self.assertIn('超时完成', issues['K7'].value)
        self.assertIn('逾期未见', issues['K7'].value)
        self.assertNotIn('未到期', issues['K7'].value)
        self.assertNotIn('不导出原文', issues['K7'].value)
        self.assertIn('首次病程', issues['K9'].value)

    def test_cell_and_row_limits_still_reject_excess(self):
        book = load_workbook(BytesIO(exchange.export([case(1)], self.catalog)))
        self.addCleanup(book.close)
        book['检查结果']['G10707'] = '符合'
        with self.assertRaisesRegex(ValueError, '超出模板范围'):
            exchange.parse(save(book), self.catalog)

    def test_full_batch_of_100_completed_charts_can_be_received(self):
        answers = {f['key']: dict(status='pass', note='') for f in self.catalog['running']['fields']}
        rows = [dict(case(i), answers=answers) for i in range(1, 101)]
        raw = exchange.export(rows, self.catalog)
        parsed = exchange.parse(raw, self.catalog, include_assignment=True)
        self.assertEqual(len(parsed), 100)
        self.assertTrue(all(r['running80'] and r['answers'] == answers for r in parsed))
