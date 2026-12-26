"""Synthetic hospital VTE workbooks. No files on disk or imported patient records."""
import unittest
from io import BytesIO

from openpyxl import load_workbook

from medical_admin import quality_vte
from qc_portal import exchange, forms


HOSPITAL = {**forms.catalog(), 'vte': quality_vte.FORM}


def saved(book):
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def case(number=1, **changes):
    row = dict(id=number, ref=f'{number:05d}', event='', kind='vte', title='合成任务',
               revision=3, month='2026-12', task=12, due='2026-12-31', mode='monthly',
               stage='归档', dept='合成科室', inspector='仅派发使用', answers={},
               grade='', state='submitted', result={})
    row.update(changes)
    return row


def answer(status, note=''):
    return dict(status=status, note=note)


class HospitalWorkbookTests(unittest.TestCase):
    def read(self, data):
        book = load_workbook(BytesIO(data))
        self.addCleanup(book.close)
        return book

    def test_physician_text_only_optional_and_isolated_from_other_rosters(self):
        old = self.read(exchange.template())
        old.active.append(['001', '合成科室', '', '运行'])
        self.assertEqual(exchange.roster(saved(old), vte=True), exchange.roster(saved(old)))
        book = self.read(exchange.template(vte=True))
        sheet = book.active
        self.assertEqual(sheet['E1'].value, '主治医师工号')
        self.assertEqual(sheet.column_dimensions['E'].number_format, '@')
        sheet.append(['001', '合成科室', '', '运行', '0012'])
        sheet.append(['002', '合成科室', '', '归档', ' '])
        rows = exchange.roster(saved(book), vte=True)
        self.assertEqual(rows[0]['physician_no'], '0012')
        self.assertNotIn('physician_no', rows[1])
        with self.assertRaises(ValueError):
            exchange.roster(saved(book))
        for value, fmt in ((12, '@'), (12, '0000'), (1.2, 'General'), ('001\t2', '@')):
            with self.subTest(value=value, fmt=fmt), self.assertRaisesRegex(ValueError, '主治医师工号'):
                sheet['E2'].value, sheet['E2'].number_format = value, fmt
                exchange.roster(saved(book), vte=True)
        sheet['E1'] = '患者姓名'
        with self.assertRaises(ValueError):
            exchange.roster(saved(book), vte=True)

    def test_mixed_dispatch_options_return_and_binding(self):
        answers = dict(risk=answer('both'), initial=answer('pass'), dynamic=answer('pending'),
                       basic=answer('fail', '合成说明'), testing=answer('na', '合成原因'),
                       conclusion=answer('no', '=1+1'))
        rows = [case(physician_no='0012', feedback='请补充', answers=answers),
                case(2, kind='blood', physician_no='禁止外带'), case(3)]
        raw = exchange.export(rows, HOSPITAL)
        book = self.read(raw)
        manifest, items = book.worksheets
        parsed = exchange.parse(raw, HOSPITAL, include_assignment=True)
        self.assertEqual(parsed[0]['answers'], answers)
        self.assertEqual(parsed[0]['assignment']['title'],
                         '合成任务\n主治医师工号  0012\n依据  ' + quality_vte.BASIS + '\n退回意见  请补充')
        self.assertNotIn('主治医师工号', manifest['C8'].value)
        self.assertNotIn('主治医师工号', manifest['C9'].value)
        self.assertEqual(items['I14'].data_type, 's')
        self.assertTrue(items['H10'].protection.locked)
        for n in range(7, items.max_row + 1):
            field = items[f'J{n}'].value
            rule, = [dv for dv in items.data_validations.dataValidation if f'G{n}' in dv]
            expected = exchange.STATUS if items[f'B{n}'].value == 2 else next(
                f['choices'] for f in HOSPITAL['vte']['fields'] if f['key'] == field)
            self.assertEqual(rule.formula1, '"' + ','.join(expected.values()) + '"')
        manifest['C7'] = manifest['C7'].value.replace('0012', '0013')
        with self.assertRaisesRegex(ValueError, '任务清单已变更'):
            exchange.parse(saved(book), HOSPITAL)

    def test_pasted_values_cannot_bypass_field_options(self):
        raw = exchange.export([case()], HOSPITAL)
        for address, value in [('G7', '符合'), ('G8', '不适用'), ('G13', '否'),
                               ('G14', '缺陷'), ('H8', 1)]:
            with self.subTest(address=address), self.assertRaises(ValueError):
                book = self.read(raw)
                book['检查结果']['G8'] = '不符合'
                book['检查结果'][address] = value
                exchange.parse(saved(book), HOSPITAL)

    def test_report_scopes_manual_conclusion_reasons_and_review_status(self):
        unknown = dict(risk=answer('unknown', '未见分组'), initial=answer('fail', '仅供核查'),
                       dynamic=answer('pass'), conclusion=answer('no', '=1+1'))
        high = dict(risk=answer('high'), initial=answer('pass'), dynamic=answer('pass'),
                    bleeding=answer('pass'), prevention=answer('pass'),
                    testing=answer('na', '未达指征'), conclusion=answer('yes'))
        rows = [case(result=dict(answers=unknown), physician_no='0002'),
                case(2, state='rectify', result=dict(answers=high)),
                case(3, state='returned'), case(4, state='excluded'), case(5, state='draft'),
                case(6, month='2026-11', state='verified')]
        book = self.read(exchange.summary(rows, HOSPITAL, '2026-12'))
        self.assertEqual(book.sheetnames, ['任务进度', '分级与整改', '问题清单', 'VTE 明细'])
        sheet = book['VTE 明细']
        self.assertEqual(sheet.max_row, 8)
        self.assertEqual([sheet[f'{col}7'].value for col in 'DEFGHIJKMNOP'],
                         ['00001', '0002', '不符合', '符合', None, None, None, None,
                          '否', '风险未明确', '已送审', 12])
        self.assertEqual(sheet['L7'].data_type, 's')
        self.assertIn('=1+1', sheet['L7'].value)
        self.assertIn('未见分组', sheet['L7'].value)
        self.assertNotIn('仅供核查', sheet['L7'].value)
        self.assertEqual([sheet[f'{col}8'].value for col in 'EHIJKMO'],
                         [None, None, '符合', '符合', '不适用', '是', '已审阅'])
        self.assertIn('未达指征', sheet['L8'].value)
        self.assertEqual([book['任务进度'][f'{col}7'].value for col in 'JKL'], [1, 1, 0])
        self.assertEqual(book['问题清单']['J7'].value, '待审阅')
        self.assertTrue(sheet.print_area)

    def test_portal_vte_and_unrelated_month_do_not_gain_hospital_fields(self):
        portal = forms.catalog()
        raw = exchange.export([case(physician_no='0002')], portal)
        self.assertNotIn('主治医师工号', self.read(raw)['任务清单']['C7'].value)
        self.assertEqual(exchange.parse(raw, portal)[0]['answers'], {})
        with self.assertRaises(ValueError):
            exchange.parse(raw, HOSPITAL)
        for rows, catalog in (([case()], portal), ([case(month='2026-11')], HOSPITAL),
                              ([case(kind='blood')], HOSPITAL)):
            report = self.read(exchange.summary(rows, catalog, '2026-12'))
            self.assertEqual(report.sheetnames, ['任务进度', '分级与整改', '问题清单'])
