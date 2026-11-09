import io
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook
from medical_admin.db import Store
from medical_admin.excel import report, workbook


class DepartmentScope(unittest.TestCase):
    def test_business_scope_preserves_directory_contacts_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp)/'test.sqlite3')
            ids = store.apply([dict(entity='departments', effective='2026-01-01', data=dict(
                name=name, category=category, status=status)) for name, category, status in [
                    ('内科', '临床', '启用'), ('检验科', '医技', '启用'),
                    ('医务科', '职能', '启用'), ('旧科室', '临床', '停用')]])['ids']
            store.apply([dict(entity='contacts', effective='2026-01-01', data=dict(
                name='医务科值班', kind='公用', department=ids[2], phone='100', status='启用'))])
            view = store.view('2026-01-01')
            self.assertEqual(view['stats']['departments'], 2)
            self.assertEqual(len(view['data']['departments']), 4)
            self.assertEqual(view['data']['contacts'][0]['department'], ids[2])
            rows = list(load_workbook(io.BytesIO(report(view, 'departments'))).active.values)
            self.assertEqual({r[0] for r in rows[2:]}, {'内科', '检验科', '旧科室'})
            rows = list(load_workbook(io.BytesIO(workbook('departments', view['data']['departments'], view['data'], view['date']))).active.values)
            self.assertIn('医务科', {r[0] for r in rows[1:]})
            store.apply([dict(entity='departments', id=ids[0], effective='2026-02-01',
                              data=dict(name='内科', category='职能', status='启用'))])
            self.assertEqual(store.view('2026-02-01')['stats']['departments'], 1)
            self.assertEqual(store.view('2026-01-01')['stats']['departments'], 2)
