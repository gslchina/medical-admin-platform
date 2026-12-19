"""Synthetic ledgers only. See MASTER_SPEC §5.3.1 and the batch 5 acceptance examples."""
import base64
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from medical_admin.db import ClosingConnection, Conflict, Store, ValidationError
from medical_admin.migrations import migrate_office_workflow
from medical_admin.office import Office, Training

DAY = '2026-07-15'
NOW = datetime(2026, 7, 15, 10, 0, tzinfo=timezone(timedelta(hours=8)))


class TrainingTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root/'synthetic.sqlite3', clock=lambda: NOW, offset=lambda _: timedelta(hours=8))
        self.training = Training(self.store)
        self.dept = self.store.apply([dict(entity='departments', effective='2026-01-01',
            data=dict(name='合成科室', category='临床', status='启用'))])['ids'][0]

    def people(self, count):
        return self.store.apply([dict(entity='people', effective='2026-01-01',
            data=dict(employee_no=f'{i:04d}', name=f'合成{i}', category='医生',
                      department=self.dept, status='在职')) for i in range(1, count+1)])['ids']

    def change(self, action, **body):
        result = self.training.change(dict(revision=self.training.read()['revision'], action=action, **body))
        self.assertEqual(result['revision'], self.training.read()['revision'])
        return result

    def task(self, **fields):
        result = self.change('task', entry=dict(title='夏季急救', department=self.dept, source='周期培训') | fields)
        return result['id']

    def get(self, identifier):
        return next(t for t in self.training.read()['items'] if t['id']==identifier)

    def session(self, identifier, **fields):
        self.change('session', id=identifier, entry=dict(date=DAY) | fields)
        return self.get(identifier)['stats']

    def test_simple_task_creates_first_session_in_same_write_or_neither(self):
        before = self.training.read()
        entry = dict(title='普通业务学习',department=self.dept)
        with self.assertRaises(ValidationError):
            self.change('task',entry=entry,first_session=dict(date=DAY,count=-3))
        self.assertEqual(self.training.read(),before)
        result = self.change('task',entry=entry,first_session=dict(date=DAY,count=35))
        self.assertEqual(result['revision'],before['revision']+1)
        stats = self.get(result['id'])['stats']
        self.assertEqual((stats['events'],stats['visits'],stats['attendees']), (1,35,[]))
        with self.assertRaises(ValidationError):
            self.change('task',id=result['id'],entry=entry,first_session=dict(date=DAY,count=35))

    def test_two_batches_guests_retakes_and_history(self):
        people = self.people(100)
        subjects = ['心肺复苏','除颤']
        key = self.task(expected=people, subjects=subjects, period='每年夏季')
        self.session(key, label='上午', people=people[:50])
        stats = self.session(key, label='下午', people=people[48:96])
        self.assertEqual((stats['events'], stats['visits'],len(stats['attendees'])), (2,98,96))
        self.assertEqual(set(stats['check']), set(people[96:]))
        self.assertEqual(set(stats['untested']),set(people[:96]))
        attempts = [dict(person=p, subject=s, date=DAY, result='未合格' if s=='除颤' and i>=94 else '合格',
                         score='58' if s=='除颤' and i>=94 else '92.5')
                    for i,p in enumerate(people[:96]) for s in subjects]
        self.change('assess',id=key, attempts=attempts)
        stats = self.get(key)['stats']
        self.assertEqual(len(stats['completed']),94)
        self.assertEqual(set(stats['retake']),set(people[94:96]))
        self.change('assess', id=key, attempts=[dict(person=people[94],subject='除颤',date=DAY,result='合格',score='90')])
        item = self.get(key)
        self.assertEqual(len(item['attempts']),193)
        scores = [a['score'] for a in item['attempts'] if a['person']==people[94] and a['subject']=='除颤']
        self.assertEqual(scores,['58','90'])
        stats = item['stats']
        self.assertEqual((stats['events'], stats['visits'],len(stats['completed'])), (2,98,95))
        self.assertEqual(stats['retake'],people[95:96])
        self.assertEqual(stats['subjects'][1]['retake'],people[95:96])
        self.assertEqual(stats['subjects'][0]['retake'],[])
        self.assertEqual(self.store.view(DAY)['stats']['people'],100)
        self.assertEqual(self.store.current(DAY)['activities'],{})
        month = self.training.summary('2026-07-01','2026-07-31')
        self.assertEqual((month['events'],month['visits'],len(month['attendees'])),(2,98,96))
        self.assertEqual(month['subjects'][1]['passed'],95)

    def test_check_before_retraining_and_exception_for_individual_subjects(self):
        p = self.people(22)
        key = self.task(expected=p[:20],subjects=['心肺复苏','除颤'],exceptions={p[0]:['心肺复苏']})
        stats = self.session(key, people=p[:16]+p[20:])
        self.assertEqual((stats['visits'],len(stats['attendees']),len(stats['covered'])),(18,18,16))
        self.assertEqual(set(stats['guests']),set(p[20:]))
        self.assertEqual(set(stats['check']),set(p[16:20]))
        self.change('review',id=key,reviews={p[16]:'请假',p[17]:'需补训'})
        stats = self.get(key)['stats']
        self.assertEqual((len(stats['check']),stats['makeup'],stats['leave']),(2,[p[17]],[p[16]]))
        self.change('assess',id=key,attempts=[dict(person=p[0],subject='心肺复苏',date=DAY,result='合格')])
        self.assertEqual(self.get(key)['stats']['completed'],[p[0]])
        self.assertNotIn(p[0],self.get(key)['stats']['subjects'][1]['untested'])
        stats = self.session(key, label='补训',people=p[16:18],makeup=True)
        self.assertEqual((stats['makeup'],stats['leave'],len(stats['check'])),([],[],2))
        self.assertEqual(stats['events'],2)

    def test_department_aggregate_included_excluded_pending_and_period_boundaries(self):
        p = self.people(2)
        key = self.task(kind='department',title='科室学习汇总', source='业务学习',
                        start='2026-07-01', end='2026-07-31', events=4, visits=86)
        self.assertEqual(self.get(key)['stats']['attendees'],[])
        stats = self.session(key,label='重点',count=20,people=p,coverage='已含')
        self.assertEqual((stats['events'],stats['visits'],len(stats['attendees'])),(4,86,2))
        self.assertEqual(stats['incomplete'],4)
        session = self.get(key)['sessions'][0]
        stats = self.session(key,**(session | dict(coverage='未含')))
        self.assertEqual((stats['events'],stats['visits']), (5,106))
        self.assertEqual(self.training.summary('2026-07-01','2026-07-31',self.dept)['visits'],106)
        stats = self.session(key,**(session | dict(coverage='待核')))
        self.assertEqual((stats['events'],stats['visits'],stats['pending']),(4,86,[session['id']]))
        short = self.training.summary('2026-07-02','2026-07-31')
        self.assertEqual((short['events'],short['visits'],short['partial']),(0,0,[key]))
        self.assertEqual(self.training.summary('2026-08-01','2026-08-31')['items'],[])
        with self.assertRaises(ValidationError):
            self.session(key, **(session | dict(coverage='已含',count=87)))
        with self.assertRaises(ValidationError):
            self.session(key, label='跨期', date='2026-08-02', count=2)
        with self.assertRaises(ValidationError):
            self.task(kind='department',source='业务学习',start='2026-07-15',end='2026-07-31',events=1,visits=1)

    def test_planned_only_totals_partial_and_retired_person_kept(self):
        p = self.people(2)
        key = self.task(expected=p, report_required=True, report_due='2026-07-20',finished=DAY)
        stats = self.session(key,label='计划中',date='',planned='2026-08-01')
        self.assertEqual((stats['events'],stats['visits'],len(stats['planned'])), (0,0,1))
        stats = self.session(key,count=8,label='签到表待补')
        self.assertEqual((stats['incomplete'],stats['attendees'],stats['makeup']), (1,[],[]))
        self.assertEqual(set(stats['check']), set(p))
        self.assertTrue(stats['report_pending'])
        self.change('task',id=key,entry=dict(reported=DAY))
        stats = self.session(key,label='有名单',count=3,people=p[:1])
        self.assertEqual((stats['events'],stats['visits'],stats['incomplete'],stats['attendees']), (2,11,2,p[:1]))
        self.assertFalse(stats['report_pending'])
        self.store.apply([dict(entity='people',effective=DAY,id=p[0],
            data=dict(self.store.current(DAY)['people'][p[0]],status='退休'))])
        self.assertEqual(self.get(key)['stats']['attendees'],p[:1])
        self.assertEqual(next(x for x in self.training.read()['people'] if x['id']==p[0])['status'],'退休')

    def test_revision_conflicts_and_invalid_batches_never_partly_write(self):
        p = self.people(2)
        key = self.task(expected=p,subjects=['除颤'])
        rev = self.training.read()['revision']
        self.session(key,people=p[:1])
        before = self.training.read()
        with self.assertRaises(Conflict):
            self.training.change(dict(revision=rev,action='task',id=key,entry=dict(title='旧编辑')))
        valid = dict(person=p[0], subject='除颤',date=DAY,result='未合格')
        for attempt in (dict(person=p[1]),dict(score='NaN'),dict(subject='未设置'),
                        dict(result='通过'),dict(date='2025-12-31'),dict(person='unknown')):
            with self.assertRaises(ValidationError):
                self.change('assess',id=key,attempts=[valid,valid|attempt])
        for fields in (dict(count=0,people=p),dict(count=-1),dict(count=True),dict(people=[p[0],p[0]]),
                       dict(people=['unknown']),dict(date='2026-02-30'),dict(label=''),dict(date='',count=1)):
            with self.assertRaises(ValidationError):
                self.session(key,**fields)
        with self.assertRaises(ValidationError):
            self.change('task',id=key,entry=dict(attempts=[valid]))
        self.assertEqual(self.training.read(),before)
        self.change('assess',id=key,attempts=[valid])
        session = self.get(key)['sessions'][0]
        with self.assertRaises(ValidationError):
            self.session(key, id=session['id'],people=p[1:])
        with self.assertRaises(ValidationError):
            self.change('task',id=key,entry=dict(subjects=['心肺复苏']))

    def test_revoking_first_person_record_cannot_orphan_training(self):
        p = self.people(1)[0]
        history = self.store.history('people',p)
        key = self.task(expected=[p])
        self.session(key,people=[p])
        before = self.training.read()
        with self.assertRaises(ValidationError):
            self.store.undo_batch(history[0]['batch'],before['revision'])
        self.assertEqual(self.training.read(),before)
        self.assertIn(p,self.store.current(DAY)['people'])

    def test_period_uses_assessment_dates_handles_backfills_and_deduplicates_across_tasks(self):
        p = self.people(2)
        key = self.task(subjects=['除颤'])
        self.session(key,people=p)
        self.session(self.task(title='另一项任务'),people=p)
        for day,result in [('2026-07-15','未合格'),('2026-07-31','合格'),('2026-07-20','未合格')]:
            self.change('assess',id=key,attempts=[dict(person=p[0],subject='除颤',result=result,date=day)])
        full = self.training.summary('2026-07-01','2026-07-31')
        self.assertEqual((full['events'],full['visits'],len(full['attendees'])),(2,4,2))
        self.assertEqual(self.get(key)['stats']['completed'],p[:1])
        july = self.training.summary('2026-07-15','2026-07-20')
        self.assertEqual(july['subjects'],[dict(subject='除颤',passed=0,failed=1)])
        resit = self.training.summary('2026-07-31','2026-07-31')
        self.assertEqual((resit['events'],resit['visits'],resit['attendees']),(0,0,[]))
        self.assertEqual(resit['subjects'],[dict(subject='除颤',passed=1,failed=0)])

    def test_first_save_is_atomic_idempotent_and_old_backup_survives(self):
        before = self.training.read()
        self.assertFalse(before['enabled'])
        self.assertFalse((self.root/'backups').exists())
        with self.assertRaises(ValidationError):
            self.task(title=' ')
        self.assertFalse(self.training.read()['enabled'])
        with patch('medical_admin.migrations.write_backup', side_effect=OSError('模拟空间不足')):
            with self.assertRaises(OSError):
                self.task()
        self.assertEqual(self.training.read(),before)
        with patch('medical_admin.migrations.log_migration',side_effect=RuntimeError('模拟日志失败')):
            with self.assertRaises(RuntimeError):
                self.task()
        self.assertEqual(self.training.read(),before)
        write = self.change('task', entry=dict(title='夏季培训',department=self.dept))
        original = self.root/'backups'/write['before_migration']
        self.store.check_backup(original,for_restore=True)
        with sqlite3.connect(original, factory=ClosingConnection) as copy:
            self.assertIsNone(copy.execute("SELECT 1 FROM sqlite_master WHERE name='training_tasks'").fetchone())
        current = list((self.root/'backups').iterdir())
        self.task(title='第二项')
        self.assertEqual(list((self.root/'backups').iterdir()),current)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM migration_log WHERE kind='training'").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT value FROM meta WHERE key='training_schema_version'").fetchone()[0],'1')
        self.store.check_backup(self.store.backup(self.root/'copies'),for_restore=True)

    def test_linked_office_notice_reuses_original_file_and_does_not_imply_sign_in(self):
        office = Office(self.store)
        item = office.change(dict(action='save', revision=office.read()['revision'],
            item=dict(kind='tasks',title='上级通知',date=DAY,status='进行中',priority='中',
                      responsible_dept_ids=[self.dept])))['items'][0]
        saved = office.change(dict(action='upload', revision=office.read()['revision'], id=item['id'],
                                   name='上级通知.txt',file='QQ=='))
        self.assertEqual(self.training.read()['notices'],[dict(id=item['id'],title=item['title'])])
        task = self.task(notice_id=item['id'])
        state = self.training.read()
        linked = state['notices'][0]
        self.assertEqual(linked['departments'],[self.dept])
        self.assertEqual(linked['files'],[dict(id=saved['files'][0]['id'],name='上级通知.txt',reported=saved['files'][0]['reported'])])
        self.assertEqual((state['files'],self.get(task)['stats']['attendees']),([],[]))
        self.assertEqual(len(office.read()['files']),1)

    def test_task_and_session_materials_are_isolated_and_versioned(self):
        office = Office(self.store)
        data = office.change(dict(action='save',revision=office.read()['revision'],item=dict(
            kind='tasks',title='合成通知',date=DAY,status='进行中',priority='中')))
        notice = data['items'][0]['id']
        key = self.task(notice_id=notice,materials=['通知'],session_materials=['签到表'])
        stats = self.session(key,count=12)
        self.assertEqual(len(stats['missing']),2)
        sid = self.get(key)['sessions'][0]['id']
        for name,scope,raw in [('通知','',b'v1'),('通知','',b'v2'),('签到表',sid,b'list')]:
            self.change('upload',id=key,slot=name,session=scope,name='合成.txt',
                        file=base64.b64encode(raw).decode())
        self.assertEqual(self.get(key)['stats']['missing'],[])
        files = self.training.read()['files']
        self.assertEqual([self.training.file(f['id'])['content'] for f in files],[b'v1',b'v2',b'list'])
        self.assertEqual(office.read()['files'],[])
        self.assertEqual(office.read()['items'],data['items'])
        with self.assertRaises(ValidationError):
            office.change(dict(action='file-delete',revision=office.read()['revision'],file_id=files[0]['id']))
        with self.assertRaises(ValidationError):
            self.change('upload',id=key,slot='签到表',session='wrong',name='a.txt',file='QQ==')
        with self.assertRaises(ValidationError):
            self.change('upload',id=key,slot='通知',session='',name='a.svg',file='QQ==')
        migrate_office_workflow(self.store,self.training.read()['revision'])
        self.assertEqual(len(self.training.read()['files']),3)
        backup = self.store.backup(self.root/'copies')
        self.store.check_backup(backup,for_restore=True)
        for sql in ["UPDATE training_files SET content=x'00'", "UPDATE training_files SET item='missing'",
                    "UPDATE training_files SET session='missing'", "UPDATE training_tasks SET payload='{}'",
                    "UPDATE meta SET value='9' WHERE key='training_schema_version'"]:
            bad = self.store.backup(self.root/'bad')
            connection = sqlite3.connect(bad)
            try:
                connection.execute(sql)
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(ValidationError):
                self.store.check_backup(bad,for_restore=True)
