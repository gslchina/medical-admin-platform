import io,tempfile,unittest
from pathlib import Path
from medical_admin.db import Store,ValidationError
from medical_admin.excel import workbook,preview
from openpyxl import load_workbook

class DepartmentLeaders(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'test.sqlite3');self.at='2026-01-01'
        self.root=self.save('departments',dict(name='合成一级',category='医技',status='启用'))
        self.child=self.save('departments',dict(name='合成二级组',category='医技',parent=self.root,status='启用'))
        self.person=self.save('people',dict(employee_no='001',name='合成组长',category='医技',department=self.child,position='组长',status='在职'))
    def save(self,kind,data,id=None,at=None):
        return self.store.apply([dict(entity=kind,id=id,data=data,effective=at or self.at)])['ids'][0]
    def row(self,kind,id,at=None):return self.store.current(at or self.at)[kind][id]
    def test_assign_and_clear_leader_preserve_actual_position(self):
        self.save('departments',dict(self.row('departments',self.child),director=self.person),self.child)
        self.assertEqual(self.row('people',self.person)['position'],'组长')
        self.save('departments',dict(self.row('departments',self.child),director=''),self.child,at='2026-02-01')
        self.assertEqual(self.row('people',self.person,'2026-02-01')['position'],'组长')
    def test_root_can_explicitly_assign_child_member_and_allow_parent_child_concurrent_roles(self):
        for dep in (self.root,self.child):self.save('departments',dict(self.row('departments',dep),director=self.person),dep)
        self.assertEqual(self.row('departments',self.root)['director'],self.person)
        with self.assertRaises(ValidationError):self.save('people',dict(self.row('people',self.person),status='退休'),self.person)
        other=self.save('departments',dict(name='其他科',category='临床',status='启用'))
        with self.assertRaises(ValidationError):self.save('people',dict(self.row('people',self.person),department=other),self.person)
    def test_position_candidates_are_suggestions_not_assignments(self):
        v=self.store.view(self.at);child=next(d for d in v['data']['departments'] if d['id']==self.child)
        self.assertEqual(child['director'],'')
        self.assertEqual(child['leader_candidate_ids'],[self.person])
        self.assertEqual(self.row('departments',self.child)['director'],'')
    def test_child_can_assign_parent_direct_member_without_changing_membership(self):
        deputy=self.save('people',dict(employee_no='002',name='合成代管人员',category='医技',department=self.root,position='副主任',status='在职'))
        sibling=self.save('departments',dict(name='另一治疗组',category='医技',parent=self.root,status='启用'))
        for dep in (self.child,sibling):
            self.save('departments',dict(self.row('departments',dep),director=deputy),dep,at='2026-02-01')
        self.assertEqual(self.row('departments',self.child)['director'],'')
        current=self.store.view('2026-02-01')
        child=next(d for d in current['data']['departments'] if d['id']==self.child)
        self.assertEqual(child['director'],deputy)
        self.assertEqual(child['people_count'],1)
        self.assertEqual(self.row('people',deputy,'2026-02-01')['department'],self.root)
        self.assertEqual(self.row('people',deputy,'2026-02-01')['position'],'副主任')
        with self.assertRaises(ValidationError):
            self.save('people',dict(self.row('people',deputy,'2026-02-01'),status='退休'),deputy,at='2026-03-01')
        with self.assertRaises(ValidationError):
            self.save('people',dict(self.row('people',deputy,'2026-02-01'),department=sibling),deputy,at='2026-03-01')
    def test_child_cannot_assign_sibling_member(self):
        sibling=self.save('departments',dict(name='兄弟组',category='医技',parent=self.root,status='启用'))
        person=self.save('people',dict(employee_no='003',name='合成兄弟组人员',category='医技',department=sibling,status='在职'))
        with self.assertRaises(ValidationError):
            self.save('departments',dict(self.row('departments',self.child),director=person),self.child)
    def test_legacy_director_header_still_imports_and_new_export_uses_leader_label(self):
        v=self.store.view(self.at);raw=workbook('departments',v['data']['departments'],v['data'],self.at)
        wb=load_workbook(io.BytesIO(raw));heads=[c.value for c in wb.active[1]]
        self.assertIn('负责人',heads)
        for c in wb.active[1]:
            if c.value=='负责人':c.value='主任'
        stream=io.BytesIO();wb.save(stream);wb.close()
        result=preview(self.store,'departments',stream.getvalue(),self.at)
        self.assertFalse(result['errors']);self.assertFalse(result['changes'])
