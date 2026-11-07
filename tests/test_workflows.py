import io
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook, Workbook
from medical_admin.db import Store, ValidationError, Conflict
from medical_admin.excel import workbook, preview
from medical_admin.schema import UNASSIGNED

class Workflows(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'app.sqlite3')
        self.a=self.save('departments',dict(name='内科',category='临床',status='启用'))
        self.b=self.save('departments',dict(name='外科',category='临床',status='启用'))
        self.ward=self.save('wards',dict(name='一病区',building='1号楼',floor='3层',status='启用'))
    def save(self,k,data,at='2026-01-01',id=None):
        return self.store.apply([dict(entity=k,id=id,effective=at,data=data)])['ids'][0]
    def person(self,**kw):
        return self.save('people',dict(employee_no='001',name='张三',category='医生',status='在职',department=UNASSIGNED,position='无')|kw)
    def row(self,k,id,at='2026-01-01'):
        return self.store.current(at)[k][id]
    def stage(self,p,dept,start,end):
        return self.save('rotations',dict(person=p,department=dept,start=start,end=end,status='有效'))
    def test_transfer_and_historical_names(self):
        p=self.person(department=self.a)
        self.save('people',dict(self.row('people',p),department=self.b),'2026-04-01',p)
        self.assertEqual(self.store.view('2026-03-31')['data']['people'][0]['current_department'],self.a)
        self.assertEqual(self.store.view('2026-04-01')['data']['people'][0]['current_department'],self.b)
        self.save('departments',dict(self.row('departments',self.a),name='综合内科'),'2026-05-01',self.a)
        self.assertEqual(self.row('departments',self.a)['name'],'内科')
        self.assertEqual(self.row('departments',self.a,'2026-05-01')['name'],'综合内科')
    def test_rotation_counts_and_settlement(self):
        p=self.person(education='硕士研究生',rotation_start='2026-01-01')
        self.assertEqual(self.row('people',p)['rotation_end'],'2026-06-30')
        self.stage(p,self.a,'2026-01-01','2026-03-31')
        self.stage(p,self.b,'2026-04-01','2026-06-30')
        v=self.store.view('2026-03-31');self.assertEqual(v['stats']['people'],1);self.assertEqual(v['stats']['rotating'],1)
        self.assertEqual(v['data']['people'][0]['current_department'],self.a)
        self.assertEqual(self.store.view('2026-04-01')['data']['people'][0]['current_department'],self.b)
        pending=self.store.view('2026-07-01')['data']['people'][0]
        self.assertEqual(pending['current_department'],self.b);self.assertEqual(pending['rotation_label'],'到期待处理')
        self.save('people',dict(self.row('people',p),department=self.b,completed_date='2026-07-01'),'2026-07-01',p)
        self.assertEqual(self.store.view('2026-07-01')['data']['people'][0]['rotation_label'],'')
        self.assertEqual(self.store.view('2026-04-01')['stats']['rotating'],1)
    def test_overlap_rejected_atomic(self):
        p=self.person();self.stage(p,self.a,'2026-01-01','2026-03-31')
        with self.assertRaisesRegex(ValidationError,'重叠'):self.stage(p,self.b,'2026-03-31','2026-04-30')
        self.assertEqual(len(self.store.current('2026-01-01')['rotations']),1)
    def test_department_counts_separate_pending_rotation(self):
        p=self.person();self.stage(p,self.a,'2026-01-01','2026-01-31')
        for at, rotating, pending in [('2026-01-31',1,0),('2026-02-01',0,1)]:
            v=self.store.view(at);d=next(d for d in v['data']['departments'] if d['id']==self.a)
            self.assertEqual(d['rotation_count'],rotating)
            self.assertEqual(d.get('pending_rotation_count'),pending)
            self.assertEqual(d['people_count'],1)
            self.assertEqual(v['stats']['rotating'],sum(d['rotation_count'] for d in v['data']['departments']))
    def test_global_bed_uniqueness_and_transfer(self):
        bed=self.save('beds',dict(number='0001',ward=self.ward,department=self.a))
        with self.assertRaises(ValidationError):self.save('beds',dict(number='0001',ward=self.ward,department=self.b))
        self.save('beds',dict(self.row('beds',bed),department=self.b),'2026-02-01',bed)
        self.assertEqual(self.store.view('2026-01-31')['stats']['beds'],1)
        depts={d['id']:d for d in self.store.view('2026-02-01')['data']['departments']}
        self.assertEqual(depts[self.a]['bed_count'],0);self.assertEqual(depts[self.b]['bed_count'],1)
    def test_future_reference_and_duplicate_guard(self):
        p=self.person(department=self.a)
        self.save('people',dict(self.row('people',p),department=self.b),'2026-06-01',p)
        with self.assertRaisesRegex(ValidationError,'停用'):
            self.save('departments',dict(self.row('departments',self.b),status='停用'),'2026-05-01',self.b)
        with self.assertRaises(ValidationError):self.person()
    def test_director_retirement_guard(self):
        p=self.person(department=self.a)
        self.save('departments',dict(self.row('departments',self.a),director=p),id=self.a)
        with self.assertRaisesRegex(ValidationError,'主任'):
            self.save('people',dict(self.row('people',p),status='退休'),'2026-06-01',p)
    def test_director_change_syncs_roles_preserving_other_jobs(self):
        p=self.person(department=self.a,position='教学秘书')
        self.save('departments',dict(self.row('departments',self.a),director=p),'2026-02-01',self.a)
        self.assertEqual(self.row('people',p,'2026-02-01')['position'],'教学秘书；科主任')
        self.save('departments',dict(self.row('departments',self.a,'2026-02-01'),director=''),'2026-03-01',self.a)
        self.assertEqual(self.row('people',p,'2026-03-01')['position'],'教学秘书')
        self.assertEqual(self.row('people',p,'2026-02-01')['position'],'教学秘书；科主任')
    def test_retirement_excludes_current_not_history(self):
        p=self.person(department=self.a)
        self.save('people',dict(self.row('people',p),status='退休'),'2026-06-01',p)
        self.assertEqual(self.store.view('2026-06-01')['stats']['people'],0)
        self.assertEqual(self.store.view('2026-05-31')['stats']['people'],1)
    def test_optimistic_lock_and_dry_run(self):
        with self.store.connect() as c:rev=self.store.revision(c)
        ch=[dict(entity='people',effective='2026-01-01',data=dict(name='测试',employee_no='002',category='医技',status='在职',department=UNASSIGNED,position='无'))]
        self.store.apply(ch,revision=rev,dry_run=True)
        self.assertEqual(len(self.store.current('2026-01-01')['people']),0)
        self.store.apply(ch,revision=rev)
        with self.assertRaises(Conflict):self.store.apply(ch,revision=rev)
    def test_excel_leading_zero_formula_and_empty_preservation(self):
        p=self.person(phone='01234567890',notes='=HYPERLINK("bad")')
        v=self.store.view('2026-01-01')
        raw=workbook('people',v['data']['people'],v['data'],'2026-01-01')
        w=load_workbook(io.BytesIO(raw));self.assertEqual(w.active['A2'].value,'001');self.assertEqual(w.active['A2'].data_type,'s')
        note_col=[c.column for c in w.active[1] if c.value=='备注'][0]
        self.assertEqual(w.active.cell(2,note_col).data_type,'s')
        w=Workbook();s=w.active;s.append(['工号','姓名','手机号']);s.append(['001','张三更新',None]);b=io.BytesIO();w.save(b)
        result=preview(self.store,'people',b.getvalue(),'2026-01-01')
        self.assertFalse(result['errors']);self.assertEqual(result['changes'][0]['data']['phone'],'01234567890')
        self.store.apply(result['changes']);self.assertEqual(self.row('people',p)['name'],'张三更新')
    def test_excel_batch_errors_do_not_write(self):
        w=Workbook();s=w.active;s.append(['工号','姓名','人员类别','在职状态']);s.append(['001','甲','医生','在职']);s.append(['001','乙','医生','在职']);b=io.BytesIO();w.save(b)
        result=preview(self.store,'people',b.getvalue(),'2026-01-01');self.assertTrue(result['errors']);self.assertFalse(self.store.current('2026-01-01')['people'])
    def test_backup_readable_and_daily_repeatable(self):
        self.person();folder=Path(self.temp.name)/'backups';self.store.daily_backup(folder);self.store.daily_backup(folder)
        self.assertEqual(len(list(folder.glob('daily-*'))),1)
        path=self.store.backup(folder);other=Store(path);self.assertEqual(other.view('2026-01-01')['stats']['people'],1)
    def test_quantity_ledger_transition_does_not_double_count(self):
        self.save('wards',dict(self.row('wards',self.ward),count_mode='数量台账'),id=self.ward)
        self.save('allocations',dict(ward=self.ward,department=self.a,count=2))
        self.save('beds',dict(number='001',ward=self.ward,department=self.a))
        self.assertEqual(self.store.view('2026-01-01')['stats']['beds'],2)
        self.save('beds',dict(number='002',ward=self.ward,department=self.a))
        self.save('wards',dict(self.row('wards',self.ward),count_mode='床位明细'),'2026-02-01',self.ward)
        self.assertEqual(self.store.view('2026-02-01')['stats']['beds'],2)
        self.assertEqual(self.store.view('2026-01-01')['stats']['beds'],2)
    def test_undo_latest_only_keeps_later_work(self):
        first=self.store.apply([dict(entity='people',effective='2026-01-01',data=dict(employee_no='01',name='甲',category='医生',status='在职',department=UNASSIGNED,position='无'))])
        self.person()
        with self.store.connect() as c:revision=self.store.revision(c)
        with self.assertRaisesRegex(ValidationError,'之后已有'):
            self.store.undo_batch(first['batch'],revision)
        self.assertEqual(len(self.store.current('2026-01-01')['people']),2)
    def test_reimport_allocation_updates_existing_pair(self):
        original=self.save('allocations',dict(ward=self.ward,department=self.a,count=10))
        w=Workbook();s=w.active;s.append(['病区','科室','开放床位数']);s.append(['一病区','内科',12]);b=io.BytesIO();w.save(b)
        result=preview(self.store,'allocations',b.getvalue(),'2026-02-01')
        self.assertFalse(result['errors']);self.assertEqual(result['changes'][0]['id'],original)
        self.store.apply(result['changes'])
        self.assertEqual(self.row('allocations',original,'2026-02-01')['count'],12)
        self.assertEqual(self.row('allocations',original,'2026-01-01')['count'],10)
    def test_duplicate_excel_headers_rejected(self):
        w=Workbook();s=w.active;s.append(['工号','工号','姓名']);s.append(['001','002','测试']);b=io.BytesIO();w.save(b)
        with self.assertRaisesRegex(ValidationError,'重复表头'):preview(self.store,'people',b.getvalue(),'2026-01-01')
    def test_linked_contacts_do_not_duplicate_phone(self):
        p=self.person(phone='123')
        with self.assertRaisesRegex(ValidationError,'人员档案'):
            self.save('contacts',dict(name='张三',kind='个人',person=p,phone='456',status='启用'))

    def test_initial_baseline_import_then_manual_change(self):
        fresh=Store(Path(self.temp.name)/'fresh.sqlite3')
        def xlsx(headers,rows):
            wb=Workbook();wb.active.append(headers)
            for row in rows:wb.active.append(row)
            raw=io.BytesIO();wb.save(raw);return raw.getvalue()
        departments=preview(fresh,'departments',xlsx(['科室名称','类别','状态'],[['新内科','临床','启用']]),'2026-01-01')
        self.assertFalse(departments['errors']);fresh.apply(departments['changes'])
        people=preview(fresh,'people',xlsx(['工号','姓名','人员类别','所属科室','职务','在职状态'],[['0001','初始人员','医生','新内科','无','在职']]),'2026-01-01')
        self.assertFalse(people['errors']);person=fresh.apply(people['changes'])['ids'][0]
        row=fresh.current('2026-01-01')['people'][person]
        fresh.apply([dict(entity='people',id=person,effective='2026-02-01',data=dict(row,phone='手动新增号码',grade='副高'))])
        self.assertEqual(fresh.current('2026-01-31')['people'][person]['phone'],'')
        self.assertEqual(fresh.current('2026-02-01')['people'][person]['phone'],'手动新增号码')
        self.assertEqual(len(fresh.history('people',person)),2)

if __name__=='__main__':unittest.main()
