"""Doctor identity, dated role changes, and compatibility with prior personnel workbooks."""
import io
import json
from pathlib import Path
import tempfile
import unittest

from openpyxl import Workbook, load_workbook

from medical_admin.db import Store, ValidationError
from medical_admin.excel import preview, workbook
from medical_admin.schema import is_qc_inspector


class InspectorRole(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / 'synthetic.sqlite3')
        self.department = dict(name='合成一科', category='临床', status='启用')
        self.first = self.save('departments', self.department)
        self.second = self.save('departments', dict(self.department, name='合成二科'))
        self.doctor = dict(employee_no='0007', name='合成医生', category='医生', department=self.first,
                           position='组长', status='在职')
        self.pid = self.save('people', self.doctor)
        self.inspector = dict(self.doctor, qc_role='科室质控员')

    def save(self, entity, data, at='2026-01-01', identifier=None):
        return self.store.apply([dict(entity=entity, data=data, effective=at, id=identifier)])['ids'][0]

    def test_assignment_transfer_revocation_and_rehire_are_dated(self):
        before = self.store.view('2026-02-01')
        self.save('people', self.inspector, '2026-02-01', self.pid)
        assigned = self.store.view('2026-02-01')
        self.assertEqual(assigned['medical_metrics'], before['medical_metrics'])
        self.assertEqual(assigned['stats'], before['stats'])
        self.assertNotIn(self.pid, next(d for d in assigned['data']['departments']
                                        if d['id'] == self.first)['leader_candidate_ids'])
        moved = dict(self.inspector, department=self.second)
        self.save('people', moved, '2026-03-01', self.pid)
        self.save('people', dict(moved, qc_role=''), '2026-04-01', self.pid)
        self.save('people', dict(moved, qc_role='', status='退休'), '2026-05-01', self.pid)
        self.save('people', dict(moved, status='退休返聘'), '2026-06-01', self.pid)
        backup = self.store.backup(Path(self.temp.name) / 'copies')
        self.store.check_backup(backup, for_restore=True)
        restored = Store(backup)
        for month, enabled in enumerate((False, True, True, False, False, True), 1):
            at = f'2026-{month:02d}-01'
            original = self.store.current(at)['people']
            self.assertEqual(original, restored.current(at)['people'])
            self.assertEqual(list(original), [self.pid])
            person = original[self.pid]
            self.assertEqual((person['employee_no'], person['position']), ('0007', '组长'))
            self.assertEqual(person['department'], self.first if month < 3 else self.second)
            self.assertEqual(is_qc_inspector(person), enabled, at)

    def test_only_employed_doctors_with_explicit_role_and_no_directorship(self):
        self.assertFalse(is_qc_inspector(dict(self.doctor, position='科室质控员')))
        for delta in (dict(category='医技'), dict(status='退休'), dict(status='离职'),
                      dict(position='科主任'), dict(position='组长； 科主任'), dict(qc_role='其他')):
            with self.subTest(delta=delta):
                invalid = dict(self.inspector, **delta)
                self.assertFalse(is_qc_inspector(invalid))
                with self.assertRaises(ValidationError):
                    self.save('people', invalid, '2026-02-01', self.pid)
        self.assertEqual(len(self.store.history('people', self.pid)), 1)
        self.assertTrue(is_qc_inspector(dict(self.inspector, position='副主任')))

    def test_director_link_conflicts_are_checked_at_future_boundaries_and_in_batches(self):
        head = dict(self.department, director=self.pid)
        self.save('departments', head, '2026-03-01', self.first)
        before = self.store.view('2026-03-01')['revision']
        with self.assertRaisesRegex(ValidationError, '2026-03-01.*负责人'):
            self.save('people', self.inspector, '2026-02-01', self.pid)
        self.assertEqual(before, self.store.view('2026-03-01')['revision'])
        self.store.apply([
            dict(entity='people', id=self.pid, effective='2026-04-01', data=self.inspector),
            dict(entity='departments', id=self.first, effective='2026-04-01', data=self.department),
        ])
        with self.assertRaisesRegex(ValidationError, '负责人'):
            self.save('departments', head, '2026-05-01', self.first)
        self.assertEqual(self.store.current('2026-05-01')['departments'][self.first]['director'], '')

    def test_old_records_load_without_rewriting_history(self):
        with self.store.connect() as c:
            payload = json.loads(c.execute('SELECT payload FROM versions WHERE id=?', (self.pid,)).fetchone()[0])
            payload.pop('qc_role')
            c.execute('UPDATE versions SET payload=? WHERE id=?', (json.dumps(payload), self.pid))
        person = self.store.current('2026-01-01')['people'][self.pid]
        self.assertEqual(person['qc_role'], '')
        self.assertFalse(is_qc_inspector(person))
        self.assertNotIn('qc_role', self.store.history('people', self.pid)[0]['payload'])
        self.store.backup(Path(self.temp.name) / 'old')

    def test_xlsx_optional_identity_preserves_numbers_and_blank_never_revokes(self):
        def upload(headers, values):
            sheet = Workbook()
            sheet.active.append(['工号', *headers])
            sheet.active.append(['0007', *values])
            stream = io.BytesIO()
            sheet.save(stream)
            sheet.close()
            return preview(self.store, 'people', stream.getvalue(), '2026-01-01')

        for headers, values in ((['兼任身份'], ['科室质控员']), (['手机号'], ['000157']),
                                (['手机号', '兼任身份'], ['000158', None])):
            result = upload(headers, values)
            self.assertEqual(result['errors'], [])
            self.assertEqual(len(result['changes']), 1)
            self.assertEqual(result['changes'][0]['id'], self.pid)
            self.store.apply(result['changes'])
        self.assertTrue(upload(['兼任身份'], ['非法选项'])['errors'])
        data = self.store.view('2026-01-01')['data']
        raw = workbook('people', data['people'], data, '2026-01-01')
        book = load_workbook(io.BytesIO(raw))
        headers, values = list(book.active.values)
        book.close()
        row = dict(zip(headers, values))
        self.assertEqual((row['工号'], row['手机号'], row['兼任身份']), ('0007', '000158', '科室质控员'))
        unchanged = preview(self.store, 'people', raw, '2026-01-01')
        self.assertEqual((unchanged['errors'], unchanged['changes']), ([], []))
