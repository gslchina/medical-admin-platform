import tempfile
import unittest
from pathlib import Path
from medical_admin.db import Store, ValidationError

class Buildings(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s=Store(Path(self.tmp.name)/'test.sqlite3')
    def save(self, entity, data):
        return self.s.apply([dict(entity=entity,effective='2026-11-09',data=data)])['ids'][0]
    def test_floor_range_and_alias(self):
        self.save('buildings',dict(name='6号楼',aliases='二期',floors=12,status='启用'))
        w=dict(name='老年康复病区',aliases='老年病区',building='6号楼',floor='13层',count_mode='数量台账',status='启用')
        with self.assertRaises(ValidationError):self.save('wards',w)
        w['floor']='12层'
        self.save('wards',w)
        self.assertEqual(self.s.view('2026-11-09')['data']['wards'][0]['aliases'],'老年病区')
    def test_mobile_beds_count_without_department(self):
        ward=self.save('wards',dict(name='病区',building='1号楼',floor='1层',count_mode='数量台账',status='启用'))
        self.save('allocations',dict(ward=ward,department='__mobile__',count=5))
        v=self.s.view('2026-11-09')
        self.assertEqual(v['stats']['beds'],5)
        self.assertEqual(v['bed_summary'][0]['department'],'__mobile__')
        from medical_admin.excel import report
        self.assertTrue(report(v,'beds').startswith(b'PK'))

    def test_floor_reduction_and_disable_rejected(self):
        bid=self.save('buildings',dict(name='6号楼',floors=12,status='启用'))
        self.save('wards',dict(name='病区',building='6号楼',floor='12层',count_mode='数量台账',status='启用'))
        for data in [dict(name='6号楼',floors=10,status='启用'),dict(name='6号楼',floors=12,status='停用'),dict(name='新楼',floors=12,status='启用')]:
            with self.assertRaises(ValidationError):
                self.s.apply([dict(entity='buildings',id=bid,effective='2026-11-09',data=data)])
    def test_mobile_export_import_and_history(self):
        from medical_admin.excel import workbook,preview
        ward=self.save('wards',dict(name='病区',building='1号楼',floor='1层',count_mode='数量台账',status='启用'))
        self.save('allocations',dict(ward=ward,department='__mobile__',count=5))
        v=self.s.view('2026-11-09')
        raw=workbook('allocations',v['data']['allocations'],v['data'],v['date'])
        result=preview(self.s,'allocations',raw,v['date'])
        self.assertEqual(result['errors'],[])
        self.assertEqual(result['changes'],[])
        self.assertEqual(self.s.view('2026-11-08')['stats']['beds'],0)
    def test_v2_migration_preserves_rows_and_password(self):
        import sqlite3
        self.save('wards',dict(name='旧病区',building='旧楼',floor='旧层',count_mode='数量台账',status='启用'))
        with self.s.connect() as c:c.execute("UPDATE meta SET value='2' WHERE key='schema'")
        auth=self.s.path.parent/'auth.json';auth.write_text('unchanged')
        upgraded=Store(self.s.path)
        self.assertEqual(upgraded.view('2026-11-09')['data']['wards'][0]['name'],'旧病区')
        self.assertEqual(auth.read_text(),'unchanged')
        self.assertEqual(len(list((self.s.path.parent/'backups').glob('before-schema-2-to-4-*'))),1)

    def test_bed_numbers_unique_per_building_and_excel_match(self):
        from medical_admin.excel import workbook,preview
        a=self.save('wards',dict(name='甲病区',building='1号楼',floor='10层',count_mode='床位明细',status='启用'))
        b=self.save('wards',dict(name='乙病区',building='6号楼',floor='10层',count_mode='床位明细',status='启用'))
        c=self.save('wards',dict(name='丙病区',building='1号楼',floor='10层',count_mode='床位明细',status='启用'))
        self.save('beds',dict(number='1001',ward=a,department='__mobile__'))
        self.save('beds',dict(number='1001',ward=b,department='__mobile__'))
        with self.assertRaises(ValidationError):self.save('beds',dict(number='1001',ward=c,department='__mobile__'))
        v=self.s.view('2026-11-09')
        raw=workbook('beds',v['data']['beds'],v['data'],v['date'])
        result=preview(self.s,'beds',raw,v['date'])
        self.assertEqual(result['errors'],[])
        self.assertEqual(result['changes'],[])
