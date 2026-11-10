import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook
from medical_admin.db import Store, ValidationError, ClosingConnection
from medical_admin.excel import workbook, preview


class ContactHierarchy(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/'test.sqlite3')
        self.at='2026-01-01'
        self.parent=self.save('departments',dict(name='总务科',category='职能',status='启用'))

    def save(self,kind,data,id=None,at=None):
        return self.store.apply([dict(entity=kind,data=data,id=id,effective=at or self.at)])['ids'][0]

    def test_contact_and_parent_excel_roundtrip_shared_numbers(self):
        child=self.save('departments',dict(name='仓库',parent=self.parent,category='职能',status='启用'))
        self.assertEqual(self.store.current(self.at)['departments'][child].get('parent'),self.parent)
        for department in (self.parent,child):
            self.save('contacts',dict(name='办公室',kind='公用',department=department,contact_name='测试联系人',short_phone='8406',extra='另一个电话：6317',status='启用'))
        view=self.store.view(self.at)
        self.assertEqual(view['data']['contacts'][0].get('contact_name'),'测试联系人')
        for kind in ('departments','contacts'):
            raw=workbook(kind,view['data'][kind],view['data'],self.at)
            result=preview(self.store,kind,raw,self.at)
            self.assertFalse(result['errors'])
            self.assertFalse(result['changes'])
            if kind=='contacts':
                legacy=load_workbook(io.BytesIO(raw))
                for cell in legacy.active[1]:
                    if cell.value=='电话名称／个人姓名':cell.value='联系人／电话名称'
                stream=io.BytesIO();legacy.save(stream);legacy.close()
                compatible=preview(self.store,kind,stream.getvalue(),self.at)
                self.assertFalse(compatible['errors'])
                self.assertFalse(compatible['changes'])

    def test_hierarchy_rejects_self_cycle_third_level_and_inactive_parent(self):
        child=self.save('departments',dict(name='仓库',parent=self.parent,category='职能',status='启用'))
        for name,parent,id in [('总务科',self.parent,self.parent),('总务科',child,self.parent),('三级',child,None)]:
            with self.assertRaises(ValidationError):self.save('departments',dict(name=name,parent=parent,category='职能',status='启用'),id)
        with self.assertRaises(ValidationError):self.save('departments',dict(name='总务科',category='职能',status='停用'),self.parent)
        self.assertEqual(self.store.current(self.at)['departments'][child].get('parent'),self.parent)

    def test_future_hierarchy_and_contact_history(self):
        self.save('departments',dict(name='仓库',parent=self.parent,category='职能',status='启用'),at='2026-06-01')
        with self.assertRaises(ValidationError):self.save('departments',dict(name='总务科',category='职能',status='停用'),self.parent,at='2026-05-01')
        contact=self.save('contacts',dict(name='办公室',kind='公用',contact_name='原联系人',department=self.parent,short_phone='0001',status='启用'))
        self.save('contacts',dict(name='办公室',kind='公用',contact_name='新联系人',department=self.parent,short_phone='0001',status='启用'),contact,at='2026-02-01')
        self.assertEqual(self.store.current(self.at)['contacts'][contact].get('contact_name'),'原联系人')
        self.assertEqual(self.store.current('2026-03-01')['contacts'][contact].get('contact_name'),'新联系人')

    def test_schema3_backup_and_lossless_upgrade(self):
        contact=self.save('contacts',dict(name='旧办公室',kind='公用',short_phone='0123',status='启用'))
        with self.store.connect() as c:
            c.execute("UPDATE meta SET value='3' WHERE key='schema'")
            before=[tuple(r) for r in c.execute('SELECT * FROM versions')]
        self.store=Store(self.store.path)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0],'4')
            self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM versions')],before)
        backups=list((self.store.path.parent/'backups').glob('before-schema-3-to-4-*'))
        self.assertEqual(len(backups),1)
        with sqlite3.connect(backups[0],factory=ClosingConnection) as c:self.assertEqual(c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0],'3')
        self.assertEqual(self.store.current(self.at)['contacts'][contact]['short_phone'],'0123')
