import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook
from medical_admin.db import Store, ValidationError, ClosingConnection
from medical_admin.excel import preview, workbook, report
from medical_admin.schema import SCHEMAS, UNASSIGNED


class PersonnelChanges(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/'app.sqlite3')
        self.department = self.save('departments', dict(name='心内科', category='临床', status='启用'))
        self.person = self.save('people', dict(employee_no='0001', name='测试医生', category='医生',
                               department=self.department, position='无', status='在职'))

    def save(self, entity, data, effective='2026-01-01', id=None):
        return self.store.apply([dict(entity=entity, data=data, effective=effective, id=id)])['ids'][0]

    def activity(self, **changes):
        return dict(person=self.person, kind='进修', start='2026-02-01', end='2026-02-28',
                    destination='某医院进修', off_duty='脱岗', returned='', status='有效', notes='') | changes

    def view(self, at):
        return self.store.view(at)

    def test_backfill_settlement_date_without_backdating_archive(self):
        row=self.store.current('2026-01-01')['people'][self.person]
        self.save('people',dict(row,completed_date='2025-11-01'),'2026-02-01',self.person)
        self.assertEqual(self.store.current('2026-02-01')['people'][self.person]['completed_date'],'2025-11-01')
        self.assertEqual(self.store.current('2026-01-01')['people'][self.person]['completed_date'],'')
        self.assertFalse(self.store.current('2025-11-01')['departments'])
        with self.assertRaisesRegex(ValidationError,'不能晚于'):
            self.save('people',dict(row,completed_date='2026-03-01'),'2026-02-01',self.person)

    def test_department_outgoing_study_deduplicates_and_follows_dates(self):
        self.save('activities',self.activity())
        self.save('activities',self.activity(destination='另一进修事项'))
        def count(at):return self.view(at)['data']['departments'][0]['study_count']
        self.assertEqual(count('2026-01-31'),0)
        self.assertEqual(count('2026-02-10'),1)
        self.assertEqual(count('2026-03-01'),1)
        self.assertEqual(self.view('2026-02-10')['data']['departments'][0]['study_person_ids'],[self.person])
        for a in self.view('2026-03-01')['data']['activities']:
            self.save('activities',dict(a,returned='2026-03-02'),'2026-03-02',a['id'])
        self.assertEqual(count('2026-03-02'),0)

    def test_required_fields_and_explicit_unassigned(self):
        data=dict(employee_no='0002',name='新员工',category='医技',status='在职',position='无')
        with self.assertRaisesRegex(ValidationError,'所属科室'):self.save('people',data)
        self.assertEqual(self.store.normalize('people',dict(data,department=UNASSIGNED,position=''))['position'],'')
        person=self.save('people',dict(data,department=UNASSIGNED))
        row=next(p for p in self.view('2026-01-01')['data']['people'] if p['id']==person)
        self.assertEqual(row['current_department'],'')
        self.assertEqual(row['rotation_label'],'待安排')
        self.assertEqual(self.view('2026-01-01')['stats']['people'],2)
        with self.assertRaisesRegex(ValidationError,'正式定科'):
            self.save('people',dict(row,completed_date='2026-01-01'),id=person)

    def test_department_on_duty_counts_follow_dated_records(self):
        for number in ['0002','0003']:
            self.save('people',dict(employee_no=number,name=number,category='医生',department=self.department,position='无',status='在职'))
        first=self.save('activities',self.activity())
        second=self.save('activities',self.activity(kind='请假',destination='事假'))
        people=self.view('2026-02-01')['data']['people']
        other=next(p['id'] for p in people if p['employee_no']=='0002')
        self.save('activities',self.activity(person=other,kind='培训',off_duty='不脱岗'))
        for id,kind,destination in [(first,'进修','某医院进修'),(second,'请假','事假')]:
            self.save('activities',self.activity(kind=kind,destination=destination,returned='2026-02-15'),'2026-02-15',id)
        for at,away,on in [('2026-02-14',1,2),('2026-02-15',0,3)]:
            v=self.view(at);d=v['data']['departments'][0]
            self.assertEqual(d['people_count'],3)
            self.assertEqual(d['off_duty_count'],away)
            self.assertEqual(d.get('on_duty_count'),on)
            wb=load_workbook(io.BytesIO(report(v,'departments')))
            headers=[c.value for c in wb.active[2]]
            values={label:wb.active.cell(3,i+1).value for i,label in enumerate(headers)}
            self.assertEqual(values.get('当前科室人数'),3)
            self.assertEqual(values.get('其中脱岗'),away)
            self.assertEqual(values.get('目前在岗'),on)
            wb.close()

    def test_import_matches_existing_department_and_requires_missing(self):
        def xlsx(department, position='无', employee='0002'):
            wb=Workbook();wb.active.append(['工号','姓名','人员类别','所属科室','职务','在职状态'])
            wb.active.append([employee,'导入人员','医生',department,position,'在职'])
            stream=io.BytesIO();wb.save(stream);return stream.getvalue()
        result=preview(self.store,'people',xlsx('心内科'),'2026-01-01')
        self.assertFalse(result['errors']);self.store.apply(result['changes'])
        self.assertEqual(len(self.view('2026-01-01')['data']['departments']),1)
        self.assertEqual(result['changes'][0]['data']['department'],self.department)
        for department,position in [('不存在科室','无'),(None,'无')]:
            result=preview(self.store,'people',xlsx(department,position,employee='0003'),'2026-01-01')
            self.assertTrue(result['errors'])
        result=preview(self.store,'people',xlsx('未定科'),'2026-02-01')
        self.assertFalse(result['errors']);self.store.apply(result['changes'])
        view=self.view('2026-02-01');raw=workbook('people',view['data']['people'],view['data'],'2026-02-01')
        wb=load_workbook(io.BytesIO(raw));heads=[c.value for c in wb.active[1]]
        self.assertEqual(wb.active.cell(3,heads.index('所属科室')+1).value,'未定科');wb.close()

    def test_away_dates_return_and_history(self):
        id=self.save('activities',self.activity())
        self.assertEqual(self.view('2026-01-31')['stats']['off_duty'],0)
        self.assertEqual(self.view('2026-02-01')['stats']['off_duty'],1)
        self.assertEqual(self.view('2026-02-28')['data']['activities'][0]['current_status'],'进行中')
        overdue=self.view('2026-03-01')
        self.assertEqual(overdue['stats']['off_duty'],1)
        self.assertEqual(overdue['stats']['overdue'],1)
        self.assertEqual(overdue['stats']['people'],1)
        self.assertEqual(overdue['data']['people'][0]['department'],self.department)
        self.save('activities',self.activity(returned='2026-03-03'),'2026-03-03',id)
        self.assertEqual(self.view('2026-03-02')['stats']['off_duty'],1)
        self.assertEqual(self.view('2026-03-03')['stats']['off_duty'],0)
        self.assertEqual(self.view('2026-03-03')['data']['activities'][0]['current_status'],'已返回')
        self.assertEqual(len(self.store.history('activities',id)),2)

    def test_extension_and_early_return_use_effective_versions(self):
        id=self.save('activities',self.activity())
        self.save('activities',self.activity(end='2026-03-31'),'2026-03-02',id)
        self.assertEqual(self.view('2026-03-01')['stats']['overdue'],1)
        self.assertEqual(self.view('2026-03-02')['stats']['overdue'],0)
        self.save('activities',self.activity(end='2026-03-31',returned='2026-03-10'),'2026-03-10',id)
        self.assertEqual(self.view('2026-03-09')['stats']['off_duty'],1)
        self.assertEqual(self.view('2026-03-10')['stats']['off_duty'],0)

    def test_overlapping_records_deduplicate_non_detached_training(self):
        self.save('activities',self.activity())
        self.save('activities',self.activity(kind='请假',destination='事假',end='2026-02-10'))
        self.save('activities',self.activity(kind='培训',destination='院内培训',off_duty='不脱岗'))
        view=self.view('2026-02-05')
        self.assertEqual(view['stats']['off_duty'],1)
        self.assertEqual(view['stats']['returning'],1)
        self.assertEqual(view['data']['departments'][0]['off_duty_count'],1)
        self.assertEqual(len(view['data']['people'][0]['activity_ids']),3)
        self.assertEqual(view['stats']['people'],1)

    def test_training_without_detachment_and_cancelled_records(self):
        self.save('activities',self.activity(off_duty='不脱岗',kind='培训'))
        self.save('activities',self.activity(status='取消'))
        view=self.view('2026-02-05')
        self.assertEqual(view['stats']['off_duty'],0)
        self.assertIn('培训中',view['data']['people'][0]['activity_labels'])
        self.assertEqual(view['stats']['returning'],0)

    def test_return_summary_waits_for_all_detached_records(self):
        self.save('activities',self.activity(kind='培训',end='2026-02-10'))
        self.save('activities',self.activity(end='2026-05-31'))
        view=self.view('2026-02-05')
        self.assertEqual(view['stats']['off_duty'],1)
        self.assertEqual(view['stats']['returning'],0)
        self.assertEqual(view['data']['people'][0]['return_expected'],'2026-05-31')
        self.assertEqual(self.view('2026-02-11')['data']['people'][0]['return_expected'],'')

    def test_return_date_must_match_effective_date(self):
        id=self.save('activities',self.activity())
        with self.assertRaisesRegex(ValidationError,'实际返回日期一致'):
            self.save('activities',self.activity(returned='2026-02-15'),'2026-02-16',id)

    def test_validation_and_retirement_guard(self):
        for record in [self.activity(end='2026-01-01'),self.activity(returned='2026-01-01'),self.activity(person='missing')]:
            with self.assertRaises(ValidationError):self.save('activities',record)
        id=self.save('activities',self.activity())
        person=self.view('2026-03-01')['data']['people'][0]
        with self.assertRaisesRegex(ValidationError,'先结束'):
            self.save('people',dict(person,status='退休'),'2026-03-01',self.person)
        self.save('activities',self.activity(returned='2026-03-01'),'2026-03-01',id)
        self.save('people',dict(person,status='退休'),'2026-03-01',self.person)
        self.assertEqual(self.view('2026-03-01')['stats']['people'],0)

    def test_director_role_does_not_append_none_as_another_job(self):
        department=self.view('2026-01-01')['data']['departments'][0]
        self.save('departments',dict(department,director=self.person),'2026-02-01',self.department)
        self.assertEqual(self.view('2026-02-01')['data']['people'][0]['position'],'无')
        self.save('departments',dict(department,director=''),'2026-03-01',self.department)
        self.assertEqual(self.view('2026-03-01')['data']['people'][0]['position'],'无')

    def activity_xlsx(self,*records):
        return workbook('activities',records,self.view('2026-01-01')['data'],'2026-01-01')

    def test_activity_reimport_is_unchanged(self):
        raw=self.activity_xlsx(self.activity())
        first=preview(self.store,'activities',raw,'2026-01-01')
        self.assertFalse(first['errors']);self.store.apply(first['changes'])
        second=preview(self.store,'activities',raw,'2026-01-01')
        self.assertEqual(second['errors'],[]);self.assertEqual(second['changes'],[])
        self.assertEqual(second['items'][0]['status'],'无变化')
        self.assertEqual(len(self.view('2026-02-01')['data']['activities']),1)

    def test_activity_import_duplicate_rows_and_conflicts(self):
        raw=self.activity_xlsx(self.activity(),self.activity())
        result=preview(self.store,'activities',raw,'2026-01-01')
        self.assertEqual(result['errors'],[]);self.assertEqual(len(result['changes']),1)
        self.assertEqual([r['status'] for r in result['items']],['新增','无变化'])
        conflict=preview(self.store,'activities',self.activity_xlsx(self.activity(),self.activity(end='2026-03-31')),'2026-01-01')
        self.assertTrue(conflict['errors'])
        self.assertEqual(len(self.view('2026-02-01')['data']['activities']),0)

    def test_returned_activity_reimport_old_file_keeps_return(self):
        raw=self.activity_xlsx(self.activity())
        id=self.save('activities',self.activity())
        self.save('activities',self.activity(returned='2026-02-15'),'2026-02-15',id)
        result=preview(self.store,'activities',raw,'2026-02-16')
        self.assertEqual(result['errors'],[]);self.assertEqual(result['changes'],[])
        self.assertEqual(self.view('2026-02-16')['stats']['off_duty'],0)
        changed=preview(self.store,'activities',self.activity_xlsx(self.activity(end='2026-03-31')),'2026-02-16')
        self.assertTrue(changed['errors'])

    def test_activity_import_keeps_distinct_overlapping_events(self):
        raw=self.activity_xlsx(self.activity(),self.activity(kind='请假',destination='事假'),self.activity(start='2026-02-05'))
        result=preview(self.store,'activities',raw,'2026-01-01')
        self.assertEqual(result['errors'],[]);self.assertEqual(len(result['changes']),3)
        self.store.apply(result['changes'])
        self.assertEqual(self.view('2026-02-05')['stats']['off_duty'],1)


class VersionMigration(unittest.TestCase):
    def test_v1_backup_and_lossless_idempotent_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'legacy.sqlite3'
            # Reproduce the original on-disk schema, not the new Store initializer.
            with sqlite3.connect(path, factory=ClosingConnection) as c:
                c.executescript('''CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                    INSERT INTO meta VALUES('schema','1');
                    CREATE TABLE versions(seq INTEGER PRIMARY KEY AUTOINCREMENT,entity TEXT NOT NULL,id TEXT NOT NULL,effective TEXT NOT NULL,payload TEXT NOT NULL,created TEXT NOT NULL,reason TEXT NOT NULL,batch TEXT NOT NULL);
                    CREATE TABLE audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,created TEXT NOT NULL,action TEXT NOT NULL,detail TEXT NOT NULL);''')
                payload={f['key']:'' for f in SCHEMAS['people']['fields']}
                payload.update(employee_no='001',name='旧档案',category='医生',status='在职')
                raw=json.dumps(payload,ensure_ascii=False)
                c.execute('INSERT INTO versions VALUES(1,?,?,?,?,?,?,?)',('people','stable-id','2026-01-01',raw,'2026-01-01','初始','batch-1'))
                c.execute("INSERT INTO audit VALUES(1,'2026-01-01','保存','原始审计')")
            store=Store(path)
            backups=list((Path(folder)/'backups').glob('before-schema-1-to-4-*.sqlite3'))
            self.assertEqual(len(backups),1)
            with sqlite3.connect(backups[0], factory=ClosingConnection) as c:
                self.assertEqual(c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0],'1')
                self.assertEqual(c.execute('SELECT payload FROM versions').fetchone()[0],raw)
            with store.connect() as c:
                self.assertEqual(c.execute('SELECT payload FROM versions').fetchone()[0],raw)
                self.assertEqual(c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0],'4')
                self.assertEqual(c.execute('SELECT detail FROM audit WHERE seq=1').fetchone()[0],'原始审计')
            view=store.view('2026-01-01')
            self.assertEqual(view['data']['people'][0]['id'],'stable-id')
            self.assertTrue(view['data']['people'][0]['needs_completion'])
            self.assertEqual(view['data']['activities'],[])
            revision=view['revision'];Store(path)
            self.assertEqual(store.view('2026-01-01')['revision'],revision)
            self.assertEqual(len(list((Path(folder)/'backups').glob('before-schema-1-to-4-*'))),1)

class OptionalPosition(unittest.TestCase):
    def test_position_optional_and_options(self):
        import tempfile
        from pathlib import Path
        from medical_admin.db import Store
        from medical_admin.schema import SCHEMAS, UNASSIGNED
        with tempfile.TemporaryDirectory() as folder:
            s=Store(Path(folder)/'test.sqlite3')
            s.apply([dict(entity='people',effective='2026-11-09',data=dict(employee_no='1',name='测试',category='医生',department=UNASSIGNED,status='在职'))])
            p=s.view('2026-11-09')['data']['people'][0]
            self.assertEqual(p['position'],'')
            self.assertFalse(p['needs_completion'])
            f=next(f for f in SCHEMAS['people']['fields'] if f['key']=='position')
            self.assertFalse(f['required'])
            self.assertEqual(f['options'],['科主任','副主任','主任助理','组长','科员'])
