import io
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook
from medical_admin.db import Store
from medical_admin.excel import report


class DepartmentRollup(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'test.sqlite3');self.at='2026-01-01'
        self.root=self.save('departments',dict(name='综合科',category='临床',status='启用'))
        self.child=self.save('departments',dict(name='专科组',parent=self.root,category='临床',status='启用'))
        self.other=self.save('departments',dict(name='其他科',category='临床',status='启用'))
        self.direct=self.person('01',self.root,'正高')
        self.member=self.person('02',self.child,'中级')
        self.save('activities',dict(person=self.member,kind='进修',start=self.at,end='2026-01-20',destination='合成测试',off_duty='脱岗',status='有效'))
        self.rotator=self.person('03',self.other,'初级',completed_date='')
        self.save('rotations',dict(person=self.rotator,department=self.child,start=self.at,end='2026-01-20',status='有效'))
        self.person('04',self.child,'副高',status='退休')

    def save(self,kind,data,id=None,at=None):
        return self.store.apply([dict(entity=kind,id=id,data=data,effective=at or self.at)])['ids'][0]

    def person(self,no,department,grade,**kw):
        return self.save('people',dict(employee_no=no,name='合成人员'+no,department=department,category='医生',status=kw.get('status','在职'),grade=grade,completed_date=kw.get('completed_date',self.at)))

    def test_parent_members_duty_study_and_rotation_roll_up_without_global_double_count(self):
        v=self.store.view(self.at);ds={d['id']:d for d in v['data']['departments']};root=ds[self.root];child=ds[self.child]
        self.assertEqual(root['people_count'],3)
        self.assertEqual(root['direct_people_count'],1)
        self.assertEqual((root['off_duty_count'],root['on_duty_count'],root['study_count'],root['rotation_count']),(1,2,1,1))
        self.assertEqual(child['people_count'],2)
        self.assertEqual(set(root['scope_department_ids']),{self.root,self.child})
        self.assertEqual(v['stats']['people'],3)
        self.assertEqual((v['stats']['departments'],v['stats']['department_children']),(2,1))

    def test_historical_parent_change_changes_scope_at_the_correct_date(self):
        old=self.store.current(self.at)['departments'][self.child]
        self.save('departments',dict(old,parent=self.other),self.child,at='2026-02-01')
        for at,n in [(self.at,3),('2026-02-01',1)]:
            root=next(d for d in self.store.view(at)['data']['departments'] if d['id']==self.root)
            self.assertEqual(root['people_count'],n)

    def test_department_export_grades_match_parent_scope_and_mark_hierarchy(self):
        wb=load_workbook(io.BytesIO(report(self.store.view(self.at),'departments')))
        self.addCleanup(wb.close);rows=list(wb.active.values);heads=rows[1]
        root=next(r for r in rows[2:] if r[0]=='综合科')
        self.assertEqual(root[3],3)
        self.assertEqual(root[6:12],(1,0,1,1,0,0))
        self.assertEqual(root[heads.index('直属人数')],1)
        self.assertEqual(root[heads.index('统计范围')],'含下级汇总')

    def test_beds_roll_up_but_allocations_keep_their_original_owner(self):
        self.save('buildings',dict(name='合成楼',floors=2,status='启用'))
        ward=self.save('wards',dict(name='合成病区',building='合成楼',floor='1层',count_mode='床位明细',status='启用'))
        self.save('beds',dict(number='001',ward=ward,department=self.child))
        v=self.store.view(self.at);root=next(d for d in v['data']['departments'] if d['id']==self.root)
        self.assertEqual(root['bed_count'],1)
        self.assertEqual(v['stats']['beds'],1)
        self.assertEqual(v['bed_summary'][0]['department'],self.child)

    def test_functional_parent_excludes_child_from_business_views_even_after_category_change(self):
        old=self.store.current(self.at)['departments'][self.root]
        self.save('departments',dict(old,category='职能'),self.root,at='2026-02-01')
        v=self.store.view('2026-02-01')
        self.assertEqual(v['stats']['department_children'],0)
        wb=load_workbook(io.BytesIO(report(v,'departments')));self.addCleanup(wb.close)
        self.assertEqual([r[0] for r in list(wb.active.values)[2:]],['其他科'])
