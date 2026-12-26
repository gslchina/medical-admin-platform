"""Single-user medical office checks. All records and databases here are synthetic."""
import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from urllib.error import HTTPError

from openpyxl import load_workbook

import test_http
from medical_admin.db import ClosingConnection, Conflict, Store, ValidationError
from medical_admin.quality import Quality, quality_version
from medical_admin.server import Handler


MONTH = '2026-12'


def seed(store):
    deps = store.apply([dict(entity='departments', effective='2026-01-01',
        data=dict(name=name, category='临床', status=status)) for name, status in
        [('合成甲科', '启用'), ('合成乙科', '启用'), ('合成停用科', '停用')]])['ids']
    staff = store.apply([dict(entity='people', effective='2026-01-01',
        data=dict(name='同名人员', employee_no='00' + str(i), category='医生', status=status,
                  department=deps[i % 2], qc_role="科室质控员" if i < 2 else "")) for i, status in enumerate(['在职', '退休返聘', '离职', '退休'])])
    return deps, staff


def roster(n=4):
    return [dict(ref=f'{i:04}', dept='合成甲科', event=f'{i:02}') for i in range(n)]


def publish_body(payload, plan):
    return dict(payload, action='publish', seed=plan['settings']['seed'],
                workRevision=plan['workRevision'], fingerprint=plan['fingerprint'])


class QualityLedger(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = datetime(2026, 12, 18, 9, tzinfo=timezone(timedelta(hours=8)))
        self.store = Store(self.root / 'synthetic.sqlite3', clock=lambda: self.now,
                           offset=lambda _: timedelta(hours=8))
        self.deps, self.staff = seed(self.store)
        self.people = self.staff['ids'][:2]
        self.service = Quality(self.store)

    def call(self, action, **body):
        return self.service.change(dict(action=action, **body))

    def listing(self, month=MONTH):
        return self.call('list', month=month)

    def plan(self, **changes):
        data = dict(month=MONTH, due='2026-12-30', mode='monthly', kind='blood', source='合成清单',
                    method='mixed', inspectors=self.people, rows=roster(), rate='25') | changes
        return publish_body(data, self.call('preview', **data))

    def publish(self, **changes):
        return self.service.change(self.plan(**changes))

    def test_read_only_until_first_confirmed_write_and_migration_rollback(self):
        start = self.listing()
        self.assertEqual({k: len(v['fields']) for k, v in start['catalog'].items()},
                         dict(archive=80, critical=6, running=107, surgery=17, blood=9, implant=8, vte=8))
        self.assertEqual(len(start['catalog']['running']['legacy']['fields']), 6)
        self.assertEqual([p['employee_no'] for p in start['people']], ['000', '001'])
        self.assertEqual([d['id'] for d in start['departments']], self.deps[:2])
        self.assertEqual(sum(self.call('overview', month=MONTH).values()), 0)
        data = self.plan()
        with self.assertRaises(Conflict):
            self.service.change(dict(data, rows=roster(3)))
        with self.store.connect() as con:
            self.assertIsNone(quality_version(con))
        self.assertFalse((self.root / 'backups').exists())
        with patch('medical_admin.quality.audit', side_effect=OSError('合成失败')):
            with self.assertRaises(OSError):
                self.service.change(data)
        self.assertEqual(start, self.listing())
        result = self.service.change(data)
        self.assertEqual(result['revision'], result['storeRevision'])
        self.assertEqual(result['revision'], start['revision'] + 1)
        copy = self.root / 'backups' / result['before_migration']
        self.store.check_backup(copy)
        self.assertEqual(Quality(Store(copy)).change(dict(action='list', month=MONTH))['rows'], [])
        with self.store.connect() as con:
            self.assertEqual(quality_version(con), 1)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM migration_log WHERE kind='quality'").fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM quality_history").fetchone()[0], 4)
        with self.assertRaises(Conflict):
            self.service.change(data)

    def test_approved_scope_monthly_and_stage(self):
        rows = roster()
        rows[0]['stage'], rows[1]['stage'] = '运行', '终末'
        for k in ('blood', 'implant', 'surgery'):
            self.assertEqual(self.publish(kind=k, rows=rows)['selected'], 4)
        for k in ('running', 'archive', 'critical', 'vte'):
            self.assertEqual(self.publish(kind=k)['selected'], 1)
        self.assertEqual(len(self.listing()['queues']['pending']), 16)
        for extra in (dict(kind='path'), dict(kind='vte'), dict(kind='archive', rows=rows),
                      dict(kind='running', rows=rows), dict(kind='blood')):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                self.plan(**extra)
        self.publish(mode='special', kind='blood', rows=rows)
        self.assertEqual([r['stage'] for r in self.listing()['rows'][:2]], ['运行', '归档'])
        self.assertEqual(self.publish(month='2027-01', rows=[], zero=True, inspectors=[])['selected'], 0)
        self.store.check_backup(self.store.path)

    def test_directory_permissions_snapshot_revision_and_undo(self):
        for changes in (dict(rows=[dict(roster()[0], dept='合成停用科')]),
                        dict(rows=[dict(roster()[0], name='伪造姓名')]), dict(inspectors=[7]),
                        dict(inspectors=self.staff['ids'][2:]), dict(fixed={'无此科室': self.people[0]})):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.plan(**changes)
        stale = self.plan()
        self.publish(fixed={'合成甲科': self.people[1]})
        with self.assertRaises(ValidationError):
            self.store.undo_batch(self.staff['batch'], self.listing()['revision'])
        self.store.apply([dict(entity='people', id=self.people[1], effective='2026-12-01',
            data=dict(name='合成更名', employee_no='998', department=self.deps[1], category='医生', status='离职'))])
        with self.assertRaises(Conflict):
            self.service.change(stale)
        view = self.listing()
        self.assertEqual({row['worker'] for row in view['rows']}, {'同名人员 · 001'})
        self.assertEqual(len(view['people']), 1)
        self.store.check_backup(self.store.path)

    def test_assignment_defaults_to_inspectors_and_freezes_worker(self):
        self.assertTrue(all(p['inspector'] for p in self.listing()['people']))
        self.publish(inspectors=self.people[:1])
        preview = self.plan(mode='special')
        self.store.apply([dict(entity='people', id=self.people[0], effective='2026-12-01',
            data=dict(name='同名人员', employee_no='000', department=self.deps[0], category='医生',
                      status='在职', qc_role=''))])
        with self.assertRaises(Conflict):
            self.service.change(preview)
        with self.assertRaises(ValidationError):
            self.plan(mode='special')
        view = self.listing()
        self.assertEqual([p['employee_no'] for p in view['people'] if p['inspector']], ['001'])
        self.assertEqual({row['worker'] for row in view['rows']}, {'同名人员 · 000'})
        self.plan(mode='special', allStaff=True)
        self.store.check_backup(self.store.path)

    def test_event_sampling_keeps_whole_selected_case_and_blocks_replay(self):
        rows = [*roster(), dict(roster()[0], event='第二次')]
        data = self.plan(kind='critical', rows=rows, unit='event', count=5, mode='special', sample=True)
        result = self.service.change(data)
        view = self.listing()
        self.assertEqual((view['tasks'][0]['population'], result['selected']), (5, 5))
        self.assertEqual(len({r['worker'] for r in view['rows'] if r['ref'] == '0000'}), 1)
        with self.assertRaises(Conflict):
            self.service.change(dict(data, workRevision=view['revision']))
        rows[-1]['dept'] = '合成乙科'
        with self.assertRaises(ValidationError):
            self.plan(kind='critical', rows=rows, unit='event', count=5, mode='special', sample=True,
                      fixed={'合成甲科': self.people[1], '合成乙科': self.people[0]})
        self.store.check_backup(self.store.path)

    def test_one_record_must_fit_the_workbook_but_direct_checks_can_continue(self):
        rows = [dict(ref='同一代号', dept='合成甲科', event=str(i)) for i in range(101)]
        with self.assertRaisesRegex(ValidationError, '100'):
            self.plan(rows=rows)
        self.assertEqual(self.publish(kind='critical', rows=rows, unit='event', count=100)['selected'], 100)
        self.assertEqual(self.publish(rows=rows, mode='direct')['selected'], 1)
        self.assertEqual(self.call('overview')['check'], 101)
        self.store.check_backup(self.store.path)

    def test_overview_matches_monthly_and_prior_queues_without_details(self):
        self.publish(month='2026-11')
        self.publish(mode='direct', kind='running', rows=roster(1), inspectors=[])
        item = self.listing()['rows'][0]
        self.assertEqual((item['inspector'], item['worker'], item['state']), ('', '医务科', 'accepted'))
        self.assertEqual(self.call('overview', month=MONTH), dict(pending=4, check=1, review=0, rectify=0, verify=0))
        form = self.listing()['catalog']['running']['fields']
        record = dict(id=item['id'], revision=1)
        saved = self.call('draft', **record, answers={form[0]['key']: {'status': 'pass'}})
        self.assertEqual(self.listing()['rows'][0]['checked'], 1)
        self.assertEqual(self.listing()['revision'], saved['storeRevision'])
        record['revision'] = saved['revision']
        self.call('submit_case', **record, items=[record], answers={f['key']: {'status': 'pass'} for f in form})
        for action, queue in [('rectify', 'review'), ('reply', 'rectify'), ('verify', 'verify')]:
            view = self.listing()
            self.assertEqual(view['queues'][queue], [record['id']])
            for key, count in self.call('overview', month=MONTH).items():
                self.assertEqual(count, len(view['queues'][key]) + len(view['otherQueues'][key]))
            self.call(action, id=item['id'], revision=view['rows'][0]['revision'], note='合成核查',
                      deadline='2026-12-29', cause='合成原因', measures='合成改进', proof='已复查')
        self.assertEqual(self.listing()['queues']['closed'], [item['id']])
        self.assertEqual(sum(self.call('overview').values()), 4)
        self.store.check_backup(self.store.path)

    def test_running_versions_survive_drafts_submission_and_restore(self):
        def task():
            self.publish(mode='direct', kind='running', rows=roster(1), running80=False,
                         settings={'running80': False})
            row = self.listing()['rows'][0]
            self.assertIs(row['running80'], True)
            self.assertEqual(row['required'], 107)
            return dict(id=row['id'], revision=1)

        old = task()
        view = self.listing()
        form = view['catalog']['running']
        settings = view['tasks'][0]['settings']
        self.assertIs(settings.pop('running80'), True)
        # Simulate a six-item task issued before the workbench version marker existed.
        with self.store.connect() as con:
            con.execute('UPDATE quality_tasks SET settings=?', (json.dumps(settings),))
        legacy = {f['key']: dict(status='pass') for f in form['legacy']['fields']}
        self.call('draft', **old, answers=legacy)
        old['revision'] += 1
        current = task()
        with self.assertRaises(ValidationError):
            self.call('submit_case', **current, items=[current], answers=legacy, running80=False)
        data = {f['key']: dict(status='pass') for f in form['fields']}
        with self.assertRaises(ValidationError):
            self.call('draft', **old, answers=data, running80=True)
        data.update({'7': dict(status='fail', note='合成首次病程超时'),
                     '80': dict(status='fail', note='合成酌扣'),
                     't01': dict(status='late', note='核实迟写', link='7'),
                     't02': dict(status='due'), 't03': dict(status='missing')})
        self.call('draft', **current, answers=data)
        current['revision'] += 1
        rows = self.listing()['rows']
        self.assertEqual([(r['running80'], r['checked'], r['required']) for r in rows],
                         [(True, 105, 107), (False, 6, 6)])
        self.assertFalse(rows[0]['complete'])
        with self.assertRaises(ValidationError):
            self.call('submit_case', **current, items=[current], answers=data)
        drafts = self.store.backup(self.root / 'copies')
        data['80']['count'] = 3
        data['t03']['note'] = '合成证据'
        for record, answers in ((old, legacy), (current, data)):
            self.call('submit_case', **record, items=[record], answers=answers)
        result = self.call('detail', id=current['id'])
        self.assertEqual((result['grade'], result['nIssues'], result['checked']), ('', 3, 107))
        self.assertEqual(result['result']['deduction'], 8)
        self.assertEqual(result['result']['answers']['t01']['link'], '7')
        self.assertTrue(result['complete'])
        handler = SimpleNamespace(server=SimpleNamespace(store=self.store, backups=self.root / 'copies'))
        saved = Handler.restore_database(handler, drafts)
        self.assertEqual(self.listing()['rows'], rows)
        Handler.restore_database(handler, handler.server.backups / saved['before_restore'])
        self.assertEqual(self.call('detail', id=current['id']), result)
        with self.store.connect() as con:
            con.execute('UPDATE quality_tasks SET settings=? WHERE id=?',
                        (json.dumps(settings), result['task']))
        with self.assertRaises(ValidationError):
            self.store.check_backup(self.store.path, for_restore=True)

    def test_running_version_is_retained_for_zero_rosters(self):
        self.publish(kind='running', rows=[], zero=True, inspectors=[])
        view = self.listing()
        settings = view['tasks'][0]['settings']
        self.assertEqual(settings['basis'], view['catalog']['running']['basis'])
        self.assertIs(settings['running80'], True)
        self.store.check_backup(self.store.path)
        report = load_workbook(BytesIO(base64.b64decode(self.call('summary', month=MONTH)['file'])))
        self.addCleanup(report.close)
        self.assertIn('80 条', report['任务进度']['D7'].value)
        self.assertIn('零申报', report['任务进度']['D7'].value)
        for marker in (1, False, 'True'):
            with self.subTest(marker=marker):
                with self.store.connect() as con:
                    con.execute('UPDATE quality_tasks SET settings=?',
                                (json.dumps(dict(settings, running80=marker)),))
                with self.assertRaises(ValidationError):
                    self.store.check_backup(self.store.path)

    def test_roster_template_and_review_before_writing(self):
        book = load_workbook(BytesIO(base64.b64decode(self.call('template')['file'])))
        book.active.append(['000123', '合成甲科', '001', '终末'])
        stream = BytesIO()
        book.save(stream)
        book.close()
        result = self.call('roster', file=base64.b64encode(stream.getvalue()).decode('ascii'))
        self.assertEqual(result['rows'][0], dict(ref='000123', dept='合成甲科', event='001', stage='归档'))
        self.assertEqual(self.listing()['rows'], [])
        self.assertFalse((self.root / 'backups').exists())

    def test_bad_marker_missing_history_or_changed_ledger_rejected(self):
        self.publish()
        for index, sql in enumerate((
                "DELETE FROM meta WHERE key='quality_schema_version'",
                "UPDATE meta SET value='99' WHERE key='quality_schema_version'",
                "DELETE FROM migration_log WHERE kind='quality'",
                'DELETE FROM quality_history WHERE item=1',
                "UPDATE quality_history SET action='excel' WHERE item=1",
                "UPDATE quality_tasks SET settings='{}'",
                "UPDATE quality_cases SET result='{}',state='submitted' WHERE id=1",
                'UPDATE quality_tasks SET selected=0',
                'DROP TABLE quality_history')):
            backup = self.store.backup(self.root / 'copies', f'test-{index}.sqlite3')
            with sqlite3.connect(backup, factory=ClosingConnection) as con:
                con.execute(sql)
            with self.subTest(sql=sql), self.assertRaises(ValidationError):
                self.store.check_backup(backup)


class QualityHTTP(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def test_auth_new_data_and_pre_quality_restore(self):
        path = '/api/quality'
        seed(self.store)
        old = self.store.backup(self.server.backups)
        body = dict(action='preview', month=MONTH, kind='running', mode='direct', due='2026-12-30',
                    source='合成直抽', rows=roster(1))
        with self.assertRaises(HTTPError) as denied:
            self.request(path, body, token=False)
        self.assertEqual(denied.exception.code, 403)
        denied.exception.close()
        plan = self.request(path, body)
        confirmed = publish_body(body, plan)
        self.request(path, confirmed)
        self.request(path, dict(action='draft', id=1, revision=1, answers={}))
        with self.assertRaises(HTTPError) as stale:
            self.request(path, confirmed)
        self.assertEqual(stale.exception.code, 409)
        stale.exception.close()
        new = self.store.backup(self.server.backups)
        for copy, count in ((old, 0), (new, 1), (old, 0)):
            self.request('/api/restore', dict(file=base64.b64encode(copy.read_bytes()).decode('ascii')))
            view = self.request(path, dict(action='list', month=MONTH))
            self.assertEqual(len(view['rows']), count)
            if count:
                self.assertEqual(view['rows'][0]['state'], 'draft')
                self.assertEqual(len(self.request(path, dict(action='detail', id=1))['history']), 2)
        self.request(path, confirmed)
        self.cookies.clear()
        with self.assertRaises(HTTPError) as locked:
            self.request(path, dict(action='overview', month=MONTH))
        self.assertEqual(locked.exception.code, 401)
        locked.exception.close()
