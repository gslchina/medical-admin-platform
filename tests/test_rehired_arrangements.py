import io,tempfile,unittest
from pathlib import Path
from openpyxl import load_workbook
from medical_admin.db import Store,ValidationError
from medical_admin.excel import report,workbook,preview

class RehiredArrangements(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'test.sqlite3');self.at='2026-11-11'
        self.root=self.save('departments',dict(name='合成一级',category='医技',status='启用'))
        self.child=self.save('departments',dict(name='合成治疗组',category='医技',parent=self.root,status='启用'))
    def save(self,kind,data,id=None,at=None):
        return self.store.apply([dict(entity=kind,id=id,data=data,effective=at or self.at)])['ids'][0]
    def person(self,no,status='在职'):
        return self.save('people',dict(employee_no=no,name='合成人员'+no,category='医技',department=self.child,grade='副高',position='组长',status=status,phone='00000000'))
    def activity(self,person,kind,off='脱岗',end='2026-11-11',returned=''):
        return self.save('activities',dict(person=person,kind=kind,start='2026-11-01',end=end,returned=returned,destination='合成安排',off_duty=off,status='有效'))
    def test_rehired_in_active_totals_leadership_rotation_and_exports(self):
        p=self.person('001','退休返聘')
        self.save('departments',dict(name='合成治疗组',category='医技',parent=self.root,status='启用',director=p),self.child)
        self.save('rotations',dict(person=p,department=self.root,start=self.at,end='2026-12-01',status='有效'))
        self.activity(p,'外派')
        v=self.store.view(self.at)
        self.assertEqual(v['stats']['people'],1);self.assertEqual(v['stats']['rehired'],1)
        self.assertEqual(v['stats']['rotating'],1);self.assertEqual(v['stats']['off_duty'],1)
        root=next(d for d in v['data']['departments'] if d['id']==self.root)
        self.assertEqual(root['people_count'],1)
        wb=load_workbook(io.BytesIO(report(v,'departments')))
        row=next(r for r in wb.active.iter_rows(min_row=3,values_only=True) if r[0]=='合成一级')
        headers=[c.value for c in wb.active[2]]
        self.assertEqual(row[headers.index('副高')],1);wb.close()
        wb=load_workbook(io.BytesIO(report(v,'rotating')));self.assertEqual(wb.active.max_row,3);wb.close()
        raw=workbook('people',v['data']['people'],v['data'],self.at)
        self.assertFalse(preview(self.store,'people',raw,self.at)['errors'])
        with self.assertRaises(ValidationError):
            row=self.store.current(self.at)['people'][p];self.save('people',dict(row,status='退休'),p)
    def test_off_duty_types_deduplicate_people_and_keep_overdue(self):
        p=self.person('001');q=self.person('002');r=self.person('003')
        self.activity(p,'外派');self.activity(p,'外派');self.activity(p,'进修',end='2026-11-10')
        self.activity(q,'培训',off='不脱岗');self.activity(r,'请假',returned=self.at)
        v=self.store.view(self.at);d=next(d for d in v['data']['departments'] if d['id']==self.root)
        self.assertEqual(d['off_duty_count'],1);self.assertEqual(d['on_duty_count'],2)
        self.assertEqual(d['off_duty_kind_counts'],{'进修':1,'外派':1})
        self.assertEqual(v['stats']['off_duty'],1);self.assertEqual(v['stats']['overdue'],1)
        self.assertEqual(next(p for p in v['data']['people'] if p['id']==q)['activity_labels'],['培训中'])

if __name__=='__main__':unittest.main()
