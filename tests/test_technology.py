"""Temporary ledger, history, versioned migration and restore tests."""
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest.mock import patch
import unittest
from urllib.error import HTTPError

import test_http
from medical_admin.db import Store, ClosingConnection, Conflict, ValidationError
from medical_admin.office import Office, Training
from medical_admin.technology import Technology, technology_version


def seed(store):
    deps = store.apply([dict(entity='departments', effective='2025-01-01',
        data=dict(name=name, category='临床',status='启用')) for name in ['合成甲科','合成乙科']])['ids']
    staff = store.apply([dict(entity='people',effective='2025-01-01',data=dict(
        name='同名人员',employee_no='00'+str(i),department=deps[i],category='医生',status='在职'))
        for i in (0,1)])
    return deps, staff


class TechnologyLedger(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = datetime(2026,11,16,9,tzinfo=timezone(timedelta(hours=8)))
        self.store = Store(self.root/'synthetic.sqlite3',clock=lambda:self.now, offset=lambda _:timedelta(hours=8))
        self.deps, staff = seed(self.store)
        self.people = staff['ids']
        self.staff_batch = staff['batch']
        self.service = Technology(self.store)

    def save(self, action, entry, key=''):
        return self.service.change(dict(action=action,revision=self.service.read()['revision'],id=key,entry=entry))

    def catalog(self, **kw):
        return self.save('catalog',dict(code='001',name='合成技术')|kw)['id']

    def project(self, tech, index=0, **kw):
        return self.save('project',dict(technology=tech,department=self.deps[index],owner=self.people[index],
                                        applied='2025-10-10')|kw)['id']

    def test_first_save_validated_before_backup_and_rollback(self):
        start = self.service.read()
        self.assertFalse(start['enabled'])
        with self.assertRaises(ValidationError):
            self.catalog(code='')
        self.assertFalse((self.root/'backups').exists())
        with patch('medical_admin.technology.log_migration', side_effect=OSError('synthetic full disk')):
            with self.assertRaises(OSError):
                self.catalog()
        self.assertEqual(start,self.service.read())
        with self.store.connect() as c:
            self.assertIsNone(technology_version(c))
        first = self.catalog()
        self.project(first)
        backups = list((self.root/'backups').glob('before-technology-*.sqlite3'))
        self.assertEqual(len(backups),2)
        for backup in backups:
            self.store.check_backup(backup)
            self.assertFalse(Technology(Store(backup)).read()['enabled'])
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM migration_log WHERE kind='technology'").fetchone()[0],1)
        with self.assertRaises(Conflict):
            self.service.change(dict(action='catalog',entry=dict(code='002',name='冲突'),revision=start['revision']))
        self.assertEqual(len(self.service.read()['catalog']),1)

    def test_two_departments_one_catalog_review_status_annual_drill_and_revision(self):
        tech = self.catalog()
        a = self.project(tech, technical='通过',technical_on='2025-12-01')
        b = self.project(tech,1,applied='2025-12-31')
        v = self.service.read(year='2025')
        self.assertEqual(v['annual']['catalog'],dict(ids=[tech],count=1))
        self.assertEqual(v['annual']['projects'],dict(ids=[a,b],count=2))
        self.assertEqual(v['kpis']['pending']['ids'],[a,b])
        self.assertIn('伦理审查 · 待审',v['project'][0]['issues'])
        entry = v['history'][a][-1]['entry']
        with self.assertRaises(ValidationError):
            self.save('project',entry|{'ethics':'通过'},a)
        with self.assertRaises(ValidationError):
            self.save('project',entry|{'patient':'拒绝多余字段'},a)
        full = entry|dict(ethics='通过',ethics_on='2025-12-30',admission='准入',admitted='2026-01-01',
                          first='2026-02-12',filing='已备案',filed='2026-02-15',status='开展中',
                          due='2026-07-01',reference='合成批次 001')
        self.save('project',full,a)
        self.assertEqual(self.service.read()['kpis']['overdue']['ids'],[a])
        ev = self.save('evaluation',dict(project=a,date='2026-07-02',due='2027-01-01'))['id']
        award = self.save('achievement',dict(project=a,date='2026-11-15',name='合成成果'))['id']
        now = self.service.read()
        self.assertEqual(now['kpis']['pending']['ids'],[b])
        self.assertEqual(now['annual']['admitted']['ids'],[a])
        self.assertEqual(now['annual']['projects']['count'],0)
        self.assertEqual(now['annual']['evaluations']['ids'],[ev])
        self.assertEqual(now['annual']['achievements']['ids'],[award])
        self.assertEqual(now['history'][a][0]['entry']['ethics'],'待审')
        self.assertIn('+08:00',now['history'][a][1]['created'])
        with self.assertRaises(ValidationError):
            self.project(tech)
        for kwargs in (dict(code='００１',name='其他'),dict(code='02',name='合成 技术')):
            with self.assertRaises(ValidationError):
                self.catalog(**kwargs)
        with self.assertRaises(ValidationError):
            self.store.undo_batch(self.staff_batch, now['revision'])
        self.assertEqual(self.service.read(),now)

    def test_graded_authorization_timeline_review_and_termination_are_append_only(self):
        surgery = self.project(self.catalog(category='分级手术'))
        entry = dict(project=surgery,person=self.people[0],scope='项目甲',effective='2026-01-01')
        with self.assertRaises(ValidationError):
            self.save('authorization',entry)
        entry['grade'] = '一级'
        first = self.save('authorization',entry)['id']
        other = self.save('authorization',entry|dict(person=self.people[1],until='2026-10-31'))['id']
        change = self.save('authorization',entry|dict(decision='变更',grade='二级',effective='2026-04-01'))['id']
        review = self.save('authorization',entry|dict(decision='复核',grade='二级',effective='2026-05-01'))['id']
        self.save('authorization',entry|dict(decision='终止',grade='二级',effective='2026-07-01'))
        def current(on):
            return set(self.service.read(on=on)['kpis']['active']['ids'])
        self.assertEqual(current('2025-12-31'),set())
        self.assertEqual(current('2026-03-31'),{first,other})
        self.assertEqual(current('2026-04-01'),{change,other})
        self.assertEqual(current('2026-06-30'),{review,other})
        self.assertEqual(current('2026-07-01'),{other})
        self.assertEqual(current('2026-10-31'),{other})
        self.assertEqual(current('2026-11-01'),set())
        for key in (first,''):
            with self.assertRaises(ValidationError):
                self.save('authorization',entry,key)
        self.assertEqual(len(self.service.read()['authorization']),5)

    def test_material_links_are_references_and_cannot_grant_privileges(self):
        training = Training(self.store)
        t = training.change(dict(revision=training.read()['revision'],action='task',
                                 entry=dict(title='合成培训',department=self.deps[0])))['id']
        office = Office(self.store)
        office.change(dict(action='save',revision=office.read()['revision'],
                           item=dict(kind='tasks',title='合成依据',priority='中',status='待处理',date='2026-06-16')))
        link = office.read()['items'][0]['id']
        tech = self.catalog()
        with self.assertRaises(ValidationError):
            self.project(tech,training='unavailable')
        self.project(tech,training=t,office=link)
        view = self.service.read()
        self.assertEqual(view['kpis']['active']['count'],0)
        self.assertEqual(view['office'],[dict(id=link,title='合成依据')])
        self.assertEqual(view['training'],[dict(id=t,title='合成培训')])
        self.assertEqual(view['project'][0]['admission'],'待定')

    def test_bad_markers_and_historical_tampering_are_rejected(self):
        self.project(self.catalog())
        for i,sql in enumerate((
                "DELETE FROM meta WHERE key='technology_schema_version'",
                "UPDATE meta SET value='99' WHERE key='technology_schema_version'",
                "UPDATE technology_records SET payload='{}' WHERE seq=1",
                "UPDATE technology_records SET created='2026-01-01' WHERE seq=2",
                "DELETE FROM migration_log WHERE kind='technology'")):
            backup = self.store.backup(self.root/'copies',f'sample-{i}.sqlite3')
            with sqlite3.connect(backup, factory=ClosingConnection) as conn:
                conn.execute(sql)
            with self.assertRaises(ValidationError):
                self.store.check_backup(backup)


class TechnologyHttp(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def test_clean_start_revision_conflict_and_bidirectional_restore(self):
        path = '/api/technology'
        old = self.store.backup(self.server.backups)
        data = self.request(path)
        with self.assertRaises(HTTPError) as denied:
            self.request(path,{},token=False)
        denied.exception.close()
        body = dict(revision=data['revision'],action='catalog',entry=dict(code='0001',name='合成新技术'))
        self.request(path,body)
        with self.assertRaises(HTTPError) as stale:
            self.request(path,body)
        self.assertEqual(stale.exception.code,409)
        stale.exception.close()
        new = self.store.backup(self.server.backups)
        def restore(file):
            self.request('/api/restore',dict(file=base64.b64encode(file.read_bytes()).decode()))
        restore(old)
        self.assertFalse(self.request(path)['enabled'])
        restore(new)
        current = self.request(path+'?year=2025&on=2025-01-02')
        self.assertEqual(current['catalog'][0]['code'],'0001')
        self.assertEqual(current['on'],'2025-01-02')
        self.assertEqual(current['year'],'2025')
