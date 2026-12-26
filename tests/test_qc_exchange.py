"""Synthetic, in-memory tests for the portal's XLSX boundary."""
import base64
import secrets
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

from qc_portal import auth, db, exchange, forms, workflow


def saved(book):
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def assignment(kind='archive', number=1, **changes):
    record = dict(id=number, revision=3, kind=kind, ref='000013', dept='合成一科',
                  stage='运行' if kind == 'running' else '归档',
                  event='002', month='2026-12', title='合成月度任务', inspector='质控员甲',
                  due='2026-12-31', answers={})
    record.update(changes)
    return record


class RosterTests(unittest.TestCase):
    def test_stage_column_and_zero_declaration(self):
        book = load_workbook(BytesIO(exchange.template()))
        self.assertEqual(book.active['D1'].value, '病历阶段')
        book.active.append(['0002', '合成一科', '01', '运行'])
        self.assertEqual(exchange.roster(saved(book))[0]['stage'], '运行')
        record = assignment('blood', stage='运行')
        catalog = forms.catalog()
        self.assertEqual(exchange.parse(exchange.export([record], catalog), catalog)[0]['stage'], '运行')
        tasks = [dict(month='2026-12', mode='monthly', kind='implant', id=3, population=0)]
        report = load_workbook(BytesIO(exchange.summary([], catalog, '2026-12', tasks)))
        self.assertEqual(report['任务进度']['H7'].value, 0)
        self.assertIn('零申报', report['任务进度']['D7'].value)

    def test_blank_template_and_codes(self):
        raw = exchange.template()
        with self.assertRaisesRegex(ValueError, '名单为空'):
            exchange.roster(raw)
        book = load_workbook(BytesIO(raw))
        sheet = book.active
        sheet.append(['000123', '合成一科', '01'])
        sheet.append(['000123', '合成一科', 2])
        sheet['C3'].number_format = '00'
        self.assertEqual(exchange.roster(saved(book)), [
            dict(ref='000123', dept='合成一科', event='01'),
            dict(ref='000123', dept='合成一科', event='02')])
        sheet.append(['000123', '合成一科', '02'])
        with self.assertRaisesRegex(ValueError, '重复'):
            exchange.roster(saved(book))

    def test_optional_event_and_header_aliases(self):
        book = Workbook()
        book.active.append(['科室名称', '检查编号'])
        book.active.append(['合成二科', '0001'])
        self.assertEqual(exchange.roster(saved(book)), [dict(ref='0001', dept='合成二科', event='')])

    def test_unknown_or_extra_fields_missing_dept_overflow(self):
        for address, value in [('A1', '姓名'), ('B1', '病历编号'), ('C1', '电话'),
                               ('B2', ''), ('D2', 'extra'), ('B2002', 'extra')]:
            with self.subTest(cell=address):
                book = load_workbook(BytesIO(exchange.template()))
                book.active.append(['000023', '合成一科', '01'])
                book.active[address] = value
                with self.assertRaises(ValueError):
                    exchange.roster(saved(book))

    def test_bad_archives_and_unsupported_content(self):
        for data in (b'', b'not xlsx', b'x' * (exchange.MAX_BYTES + 1)):
            with self.assertRaises(ValueError):
                exchange.roster(data)
        for part in ('xl/vbaProject.bin', '../outside.xml', 'xl/activeX/activeX1.xml'):
            with self.subTest(part=part):
                stream = BytesIO(exchange.template())
                with ZipFile(stream, 'a') as z:
                    z.writestr(part, b'unsupported')
                with self.assertRaises(ValueError):
                    exchange.roster(stream.getvalue())
        book = load_workbook(BytesIO(exchange.template()))
        book.active.append(['000023', '合成一科'])
        book.active['A2'].hyperlink = 'https://example.invalid/'
        with self.assertRaises(ValueError):
            exchange.roster(saved(book))


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        self.catalog = forms.catalog()

    def test_all_kinds_blank_and_filled_roundtrip(self):
        rows = [assignment(k, i, event=str(i).zfill(3))
                for i, k in enumerate(self.catalog, 1)]
        untouched = exchange.parse(exchange.export(rows, self.catalog), self.catalog)
        self.assertTrue(all(not task['answers'] for task in untouched))
        for task in rows:
            task['answers'] = {
                f['key']: dict(status='pass', note='') for f in self.catalog[task['kind']]['fields']}
        parsed = exchange.parse(exchange.export(rows, self.catalog), self.catalog)
        self.assertEqual(len(parsed), 8)
        for original, record in zip(rows, parsed):
            self.assertEqual(record, {key: original[key] for key in record})
            self.assertTrue(forms.validate(record['kind'], record['answers'], final=True)['complete'])

    def test_excel_input_taken_into_account_once_and_layout(self):
        book = load_workbook(BytesIO(exchange.export([assignment()], self.catalog)))
        self.assertEqual(book.sheetnames, ['任务清单', '检查结果'])
        overview, sheet = book.worksheets
        self.assertEqual(overview['E7'].value, '000013')
        self.assertEqual(sheet.freeze_panes, 'D7')
        self.assertEqual(sheet.print_title_rows, '$1:$6')
        self.assertEqual(sheet.max_row, 86)
        self.assertFalse(sheet['G7'].protection.locked)
        self.assertTrue(sheet['B7'].protection.locked)
        self.assertEqual(len(sheet.data_validations.dataValidation), 3)
        for n in range(7, 87):
            sheet[f'G{n}'] = '符合'
        sheet['G9'] = '缺陷'
        sheet['H9'] = 2
        sheet['I9'] = '合成缺项'
        sheet['G86'] = '缺陷'
        sheet['I86'] = '合成第八十条说明'
        answers = exchange.parse(saved(book), self.catalog)[0]['answers']
        with self.assertRaisesRegex(ValueError, '80'):
            forms.validate('archive', answers, final=True)
        sheet['H86'] = 4
        answers = exchange.parse(saved(book), self.catalog)[0]['answers']
        scored = forms.validate('archive', answers, final=True)
        self.assertEqual(scored['deduction'], 6)
        self.assertEqual(scored['grade'], '甲')

    def test_literal_text_basis_and_return_note_survive(self):
        row = assignment('vte', inspector=None, title='=1+1', feedback='请补充',
                         settings='{"basis":"合成规范"}',
                         answers={'basis': dict(status='fail', note='=1+1')})
        blob = exchange.export([row], self.catalog)
        book = load_workbook(BytesIO(blob))
        self.assertIn('合成规范', book.worksheets[0]['C7'].value)
        self.assertIn('请补充', book.worksheets[0]['C7'].value)
        self.assertEqual(book.worksheets[1]['I7'].data_type, 's')
        self.assertEqual(exchange.parse(blob, self.catalog)[0]['answers'], row['answers'])

    def test_reject_wrong_template_and_changed_metadata(self):
        blob = exchange.export([assignment('blood')], self.catalog)
        for sheet, cell, value in [
                (0, 'K3', 'QC-STALE'), (0, 'B6', 'wrong'), (0, 'E7', '0000139'),
                (0, 'K7', 99), (1, 'J7', 'unknown'), (1, 'E7', 'wrong'),
                (1, 'G7', '通过'), (1, 'I7', '=1+1'), (1, 'I7', 'a' * 501)]:
            with self.subTest(sheet=sheet, cell=cell):
                book = load_workbook(BytesIO(blob))
                book.worksheets[sheet][cell] = value
                with self.assertRaises(ValueError):
                    exchange.parse(saved(book), self.catalog)
        with self.assertRaises(ValueError):
            exchange.parse(exchange.template(), self.catalog)

    def test_reject_duplicate_and_missing_details(self):
        blob = exchange.export([assignment('blood')], self.catalog)
        for duplicate in (True, False):
            book = load_workbook(BytesIO(blob))
            sheet = book.worksheets[1]
            if duplicate:
                sheet.append([cell.value for cell in sheet[7]])
            else:
                sheet.delete_rows(7)
            with self.assertRaises(ValueError):
                exchange.parse(saved(book), self.catalog)
        with self.assertRaises(ValueError):
            exchange.export([assignment(), assignment()], self.catalog)
        with self.assertRaises(ValueError):
            exchange.export([assignment()] * 101, self.catalog)

    def test_online_and_excel_versions_share_a_single_atomic_batch(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'synthetic.sqlite3'
        db.initialize(path)
        conn = db.connect(path)
        self.addCleanup(conn.close)
        manager = auth.bootstrap(conn, 'qc_office', '模拟医务科', secrets.token_urlsafe())

        def call(action, **body):
            return workflow.handle(conn, dict(id=manager), action, body)

        task = dict(month='2026-12', due='2026-12-31', source='合成名单', kind='blood',
                    mode='direct', rows=[dict(ref='00013', dept='合成一科', event=event)
                                         for event in ('01', '02')])
        plan = call('preview', **task)
        call('publish', seed=plan['settings']['seed'], fingerprint=plan['fingerprint'], **task)
        ids = [r['id'] for r in call('list', month='2026-12')['rows']]

        def completed():
            book = load_workbook(BytesIO(base64.b64decode(call('export', ids=ids)['file'])))
            sheet = book['检查结果']
            for i in range(7, sheet.max_row + 1):
                sheet[f'G{i}'] = '符合'
            return base64.b64encode(saved(book)).decode()

        upload = completed()
        initial = call('preview_excel', file=upload)
        self.assertEqual([i['status'] for i in initial], ['ready', 'ready'])
        changed = load_workbook(BytesIO(base64.b64decode(upload)))
        changed['检查结果']['G7'] = '缺陷'
        changed['检查结果']['I7'] = '合成补充意见'
        replacement = base64.b64encode(saved(changed)).decode()
        # The two files have identical per-item readiness and revisions, but different answers.
        self.assertEqual([i['status'] for i in call('preview_excel', file=replacement)],
                         ['ready', 'ready'])
        with self.assertRaises(RuntimeError):
            call('import_excel', file=replacement, preview=initial)
        self.assertEqual(call('detail', id=ids[0])['revision'], 1)
        call('draft', id=ids[1], revision=1, answers={'indication': {'status': 'pass'}})
        with self.assertRaises(RuntimeError):
            call('import_excel', file=upload, preview=initial)
        self.assertEqual(call('detail', id=ids[0])['revision'], 1)
        self.assertEqual(call('preview_excel', file=upload)[1]['status'], 'conflict')
        current = completed()
        call('import_excel', file=current, preview=call('preview_excel', file=current))
        self.assertEqual([i['status'] for i in call('preview_excel', file=current)], ['same', 'same'])
        self.assertEqual(call('detail', id=ids[1])['channel'], 'excel')
        report = load_workbook(BytesIO(base64.b64decode(call('summary', month='2026-12')['file'])))
        sheet = report['任务进度']
        self.assertEqual(sheet['G7'].value, 1)  # One admission, two events.
        self.assertEqual(sheet['H7'].value, 2)
        self.assertEqual(sheet['J7'].value, 2)  # Submitted and still awaiting review.
        self.assertEqual(sheet['K7'].value, 0)

    def test_report_scopes_completed_grades_and_remediation(self):
        def item(i, state, mode='monthly', task=1, month='2026-12'):
            result = dict(answers={'1': dict(status='fail', note='不应导出的原话')})
            return assignment(number=i, month=month, state=state, mode=mode, task=task,
                              event=str(i), result=result, grade='丙', worker='不应导出的名字')

        states = ['assigned', 'excluded', 'returned', 'submitted', 'closed',
                  'rectify', 'replied', 'verified']
        rows = [item(i, state) for i, state in enumerate(states, 1)]
        rows += [item(9, 'submitted', 'direct', 2), item(10, 'accepted', 'special', 3),
                 item(11, 'closed', task=4, month='2026-11')]
        book = load_workbook(BytesIO(exchange.summary(rows, self.catalog, '2026-12')))
        self.assertEqual(book.sheetnames, ['任务进度', '分级与整改', '问题清单'])
        progress, grades, issues = book.worksheets
        counts = {r[2]: r[5:] for r in progress.iter_rows(min_row=7, values_only=True)}
        self.assertEqual(set(counts), {'月度检查', '临时专项', '医务科抽检'})
        self.assertEqual(counts['月度检查'], (1, 1, 7, 2, 1, 4, 4, 0, 7))
        levels = {r[2]: r[5:] for r in grades.iter_rows(min_row=7, values_only=True)}
        self.assertEqual(levels['月度检查'], (4, 0, 0, 4, 1, 1, 1))
        self.assertEqual(levels['医务科抽检'], (0, 0, 0, 0, 0, 0, 0))
        self.assertEqual(issues.max_row, 12)
        self.assertEqual(sum(c.value == '待审阅' for c in issues['J']), 2)
        for sheet in book:
            for row in sheet.iter_rows(values_only=True):
                self.assertNotIn('不应导出', str(row))

    def test_empty_month_printable(self):
        book = load_workbook(BytesIO(exchange.summary([], self.catalog, '2026-12')))
        for sheet in book:
            self.assertIn('2026-12', sheet['B2'].value)
            self.assertIn('本期没有', sheet['B7'].value)
            self.assertTrue(sheet.print_area)
