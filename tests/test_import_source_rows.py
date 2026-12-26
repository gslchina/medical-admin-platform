"""People import diagnostics retain real worksheet rows and the original write boundary."""
import unittest
from unittest.mock import patch

from medical_admin.db import ValidationError
from medical_admin.excel import preview
import test_excel_import_preview as excel


class PersonnelImportSources(unittest.TestCase):
    base = excel.ExcelImportPreview
    setUp, revision, save, at = base.setUp, base.revision, base.save, base.at
    headers = ['工号', '姓名', '人员类别', '所属科室', '在职状态', '手机号']

    def inspect(self, rows):
        original = self.revision()
        result = preview(self.store, 'people', excel.spreadsheet(self.headers, rows, '人员'), self.at)
        self.assertEqual(self.revision(), original)
        return result

    def person_row(self, number, phone):
        return [number, '合成同名', '医生', '模拟科室', '在职', phone]

    def test_all_actual_updates_and_other_errors_are_located_in_one_preview(self):
        for number in ('0001', '0027'):
            with self.subTest(number=number):
                rows = [self.person_row(number, '0188'), [], self.person_row(number, '0199'),
                        ['0045', '合成同名', '医生', '未知科室', '在职', '0222']]
                result = self.inspect(rows)
                self.assertEqual(result['changes'], [])
                errors = {str(r['row']): r['message'] for r in result['errors']}
                self.assertEqual(set(errors), {'2、4', '5'})
                self.assertIn(number, errors['2、4'])
                self.assertIn('一行', errors['2、4'])
                self.assertNotIn('employee_no', str(errors))
                self.assertEqual([r['status'] for r in result['items']], ['冲突', '冲突', '错误'])

    def test_single_new_row_reports_later_effective_date_not_an_invented_second_source(self):
        later = '2026-12-20'
        self.save('people', dict(name='合成未来', employee_no='0005', category='医生',
                                 department=self.department, status='在职'), later)
        result = self.inspect([self.person_row('0005', '0007')])
        self.assertEqual(result['changes'], [])
        self.assertEqual(len(result['errors']), 1)
        conflict = result['errors'][0]
        self.assertEqual(str(conflict['row']), '2')
        self.assertIn(later, conflict['message'])
        self.assertIn('工号 0005', conflict['message'])
        self.assertNotIn('employee_no', conflict['message'])
        self.assertNotIn('一行', conflict['message'])

    def test_duplicate_contact_edits_locate_only_real_writes(self):
        headers = ['电话名称／个人姓名', '类型', '关联人员', '备注']
        data = [['合成甲', '个人', '0001', note] for note in ('甲', '', '乙')]
        result = preview(self.store, 'contacts', excel.spreadsheet(headers, data), self.at)
        self.assertEqual(result['changes'], [])
        self.assertEqual(result['errors'][0]['row'], '2、4')
        self.assertIn('联系人', result['errors'][0]['message'])
        self.assertNotIn(self.person, str(result['errors']))
        self.assertEqual([r['status'] for r in result['items']], ['冲突', '无变化', '冲突'])

    def test_original_dry_run_and_unrelated_batch_errors_are_preserved(self):
        row = self.person_row('0031', '0088')
        with patch.object(self.store, 'apply', wraps=self.store.apply) as apply:
            result = self.inspect([row, row])
            self.assertEqual(result['changes'], [])
            self.assertEqual(apply.call_count, 1)
            self.assertTrue(apply.call_args.kwargs['dry_run'])
        with patch.object(self.store, 'apply', side_effect=ValidationError('其他批次问题')):
            result = self.inspect([row])
        self.assertEqual(result['errors'], [dict(row='整批', message='其他批次问题')])

    def test_one_unchanged_row_does_not_block_a_single_update(self):
        result = self.inspect([['0001', '合成甲'], [], self.person_row('0001', '0015')])
        self.assertFalse(result['errors'])
        self.assertEqual([r['status'] for r in result['items']], ['无变化', '更新'])
        self.assertEqual(len(result['changes']), 1)
        self.assertEqual(result['changes'][0]['id'], self.person)
        self.store.apply(result['changes'])
        self.assertEqual(self.store.current(self.at)['people'][self.person]['phone'], '0015')

    def test_same_name_is_not_a_duplicate_key_and_identical_new_writes_still_block(self):
        a, b = self.person_row('0028', '0021'), self.person_row('0029', '0022')
        duplicate = self.inspect([a, b, a, b, a])
        self.assertEqual(duplicate['changes'], [])
        self.assertEqual([e['row'] for e in duplicate['errors']], ['2、4、6', '3、5'])
        ok = self.inspect([a, b])
        self.assertFalse(ok['errors'])
        self.assertEqual([r['data']['employee_no'] for r in ok['changes']], ['0028', '0029'])
