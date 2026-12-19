"""Excel import previews against an isolated, dated personnel record."""
import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from medical_admin.db import Store
from medical_admin.excel import preview


def spreadsheet(headers, rows, title='院内电话'):
    book = Workbook()
    book.active.title = title
    book.active.append(headers)
    for row in rows:
        book.active.append(row)
    output = io.BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


class ExcelImportPreview(unittest.TestCase):
    at = '2026-12-10'
    headers = ['电话名称／个人姓名', '类型', '关联人员', '手机号／固定电话', '短号', '状态', '备注']

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'synthetic.sqlite3')
        self.department = self.save('departments', dict(
            name='模拟科室', category='临床', status='启用', notes='原备注'))
        self.person = self.save('people', dict(
            name='合成甲', employee_no='0001', department=self.department, category='医生',
            phone='0011', short_phone='0071', status='在职'))
        self.contact = self.save('contacts', dict(
            name='合成甲', kind='个人', person=self.person, status='启用'))

    def save(self, entity, data, at='2026-12-01', key=None):
        result = self.store.apply([dict(entity=entity, effective=at, data=data, id=key)])
        return result['ids'][0]

    def revision(self):
        with self.store.connect() as connection:
            return self.store.revision(connection)

    def contacts(self, *rows):
        raw = spreadsheet(self.headers, [['合成甲', '个人', '0001', *row] for row in rows])
        rev = self.revision()
        result = preview(self.store, 'contacts', raw, self.at)
        self.assertEqual(self.revision(), rev)
        return result

    def test_phone_only_update_is_visible_and_preserves_other_dates(self):
        current = self.store.current(self.at)['people'][self.person]
        self.save('people', dict(current, short_phone='0090'), '2026-12-20', self.person)
        result = self.contacts((None, '0072'))
        self.assertFalse(result['errors'])
        row, = result['items']
        self.assertEqual(row['status'], '更新')
        self.assertEqual(row['diffs'], [
            dict(entity='people', field='short_phone', before='0071', after='0072')])
        change, = result['changes']
        self.assertEqual((change['id'], change['effective']), (self.person, self.at))
        self.store.apply(result['changes'], revision=self.revision())
        for day, number in [('09', '0071'), ('10', '0072'), ('19', '0072'), ('20', '0090')]:
            state = self.store.current('2026-12-' + day)
            self.assertEqual(state['people'][self.person]['short_phone'], number)
            self.assertEqual(state['contacts'][self.contact]['short_phone'], '')
        repeated = self.contacts((None, '0072'))
        self.assertFalse(repeated['changes'])
        self.assertEqual(repeated['items'][0]['status'], '无变化')

    def test_one_source_row_can_change_two_records(self):
        result = self.contacts(('0012', '0072', '启用', '新备注'))
        self.assertFalse(result['errors'])
        self.assertCountEqual([c['id'] for c in result['changes']], [self.person, self.contact])
        item, = result['items']
        self.assertIn('diffs', item)
        self.assertCountEqual(item['diffs'], [
            dict(entity='contacts', field='notes', before='', after='新备注'),
            dict(entity='people', field='phone', before='0011', after='0012'),
            dict(entity='people', field='short_phone', before='0071', after='0072')])

    def test_same_or_complementary_numbers_share_one_person_update(self):
        result = self.contacts(('0012', None), (None, '0072'), (None, '0072'))
        self.assertFalse(result['errors'])
        self.assertNotIn('无变化', [i['status'] for i in result['items']])
        change, = result['changes']
        self.assertEqual(change['id'], self.person)
        self.assertEqual((change['data']['phone'], change['data']['short_phone']), ('0012', '0072'))
        self.assertEqual([[d['field'] for d in row['diffs']] for row in result['items']],
                         [['phone'], ['short_phone'], ['short_phone']])

    def test_duplicate_new_contacts_report_all_rows_by_employee_even_without_numbers(self):
        for number in ('0002', '0003', '0004'):
            self.save('people', dict(name='合成乙', employee_no=number, department=self.department,
                                     category='医生', status='在职'))
        rows = [
            ['合成乙', '个人', '0002', None, None, '启用'],
            ['合成乙', '个人', '0003', None, '0088', '启用'],
            ['合成乙', '个人', '0004', None, '0088', '启用'],
            ['值班医生', '个人', ' 0002 ', None, None, '启用', '夜班'],
            ['合成乙', '个人', '0003', None, '0088', '启用'],
            ['合成乙', '个人', '0002', None, None, '启用'],
        ]
        revision = self.revision()
        result = preview(self.store, 'contacts', spreadsheet(self.headers, rows), self.at)
        self.assertEqual(self.revision(), revision)
        self.assertEqual(len(result['errors']), 2)
        self.assertFalse(result['changes'])
        messages = {e['row']: e['message'] for e in result['errors']}
        self.assertIn('0002', messages['2、5、7'])
        self.assertIn('0003', messages['3、6'])
        self.assertEqual([i['row'] for i in result['items'] if i['status'] == '冲突'], [2, 3, 5, 6, 7])

    def test_new_contact_reports_first_later_link_after_same_day_corrections(self):
        person = self.save('people', dict(name='合成乙', employee_no='0002', department=self.department,
                                          category='医生', status='在职'))
        linked = dict(name='合成乙', kind='个人', person=person, status='启用')
        public = dict(name='科室电话', kind='公用', short_phone='0088', status='启用')
        cid = self.save('contacts', linked, '2026-12-15')
        self.save('contacts', public, '2026-12-15', cid)
        raw = spreadsheet(self.headers, [
            ['值班室', '公用', None, None, '0055', '启用'],
            ['合成乙', '个人', '0002', None, '0072', '启用'],
        ])
        allowed = preview(self.store, 'contacts', raw, self.at)
        self.assertFalse(allowed['errors'])
        self.assertEqual(len(allowed['changes']), 3)

        self.save('contacts', linked, '2026-12-22', cid)
        self.save('contacts', linked, '2026-12-20', cid)
        self.save('contacts', public, '2026-12-25', cid)
        revision = self.revision()
        result = preview(self.store, 'contacts', raw, self.at)
        self.assertEqual(self.revision(), revision)
        self.assertFalse(result['changes'])
        error, = result['errors']
        self.assertEqual(error['row'], 3)
        self.assertIn('0002', error['message'])
        self.assertIn('2026-12-20', error['message'])
        self.assertEqual(result['items'][1]['status'], '冲突')
        self.assertEqual(self.store.current('2026-12-20')['contacts'][cid]['person'], person)

    def test_conflicting_numbers_report_all_rows_even_if_one_matches_original(self):
        for rows in [
            [(None, '0072'), (None, '0073')], [(None, '0073'), (None, '0072')],
            [(None, '0071'), (None, '0072')], [(None, '0072'), ('0012', '0071')],
            [('0011', None), ('0012', None)], [('0012', None), ('0012', None), ('0013', None)]
        ]:
            with self.subTest(rows=rows):
                result = self.contacts(*rows)
                self.assertTrue(result['errors'])
                self.assertFalse(result['changes'])
                error, = result['errors']
                self.assertIn('0001', error['message'])
                self.assertEqual(str(error['row']), '2、3、4' if len(rows) == 3 else '2、3')

    def test_invalid_contact_cannot_contribute_to_a_save(self):
        result = self.contacts(('0012', None), (None, '0072', '非法状态'))
        self.assertEqual([e['row'] for e in result['errors']], [3])
        self.assertFalse(result['changes'])

    def test_whitespace_is_blank_but_zero_is_a_value(self):
        self.assertFalse(self.contacts((' \u3000', '\t '))['changes'])
        raw = spreadsheet(['科室名称', '备注'], [['模拟科室', '  '], [' ', '\u3000']])
        result = preview(self.store, 'departments', raw, self.at)
        self.assertFalse(result['errors'])
        self.assertFalse(result['changes'])
        self.assertEqual(len(result['items']), 1)
        zero, = self.contacts((None, 0))['changes']
        self.assertEqual(zero['data']['short_phone'], '0')

    def test_unlinked_phone_changes_stay_on_the_contact(self):
        for kind in ('公用', '个人'):
            name = kind + '电话'
            cid = self.save('contacts', dict(name=name, kind=kind, short_phone='0081', status='启用'))
            raw = spreadsheet(['电话名称／个人姓名', '短号'], [[name, '0082']])
            result = preview(self.store, 'contacts', raw, self.at)
            self.assertFalse(result['errors'])
            change, = result['changes']
            self.assertEqual(change['id'], cid)
            self.assertEqual(result['items'][0].get('diffs'), [
                dict(entity='contacts', field='short_phone', before='0081', after='0082')])

    def test_identifies_assigned_people_and_departments_without_technical_ids(self):
        self.save('departments', dict(name='康复科', category='临床', status='启用'))
        people = spreadsheet(['工号', '所属科室'], [['0001', '康复科']], title='调科名单')
        result = preview(self.store, 'people', people, self.at)
        self.assertFalse(result['errors'])
        self.assertEqual(result.get('sheet'), '调科名单')
        item, = result['items']
        self.assertIn('0001', item['name'])
        self.assertEqual(item['diffs'], [
            dict(entity='people', field='department', before='模拟科室', after='康复科')])
        trip = spreadsheet(['人员', '类型', '开始日期', '预计结束日期', '事项及去向', '是否脱岗', '记录状态'],
                           [['0001', '外派', self.at, '2026-12-25', '合成支援', '脱岗', '有效']])
        result = preview(self.store, 'activities', trip, self.at)
        self.assertFalse(result['errors'])
        item, = result['items']
        for value in ['0001', '合成甲', self.at]:
            self.assertIn(value, item['name'])
        self.assertNotIn(self.person, str(item))
