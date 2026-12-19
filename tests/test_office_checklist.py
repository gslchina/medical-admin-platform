import base64
import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError

import test_http
from medical_admin.db import ClosingConnection, Conflict
from medical_admin.office import Office


class OfficeChecklist(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def change(self, action, **values):
        body = dict(action=action, revision=self.request('/api/office')['revision'])
        return self.request('/api/office', body | values)

    def migrate(self):
        self.request('/api/office/work-items/migrate', {'revision': self.request('/api/office')['revision']})

    def new_item(self, **fields):
        result = self.change('work-save', item={'title':'合成协调事项', 'date':'2026-12-05'} | fields)
        return next(row for row in result['items'] if row['id'] == result['item_id'])

    def reject(self, status, function, *args, **kwargs):
        with self.assertRaises(HTTPError) as error:
            function(*args, **kwargs)
        with error.exception as response:
            self.assertEqual(response.code, status)

    def test_checklist_lifecycle_uses_server_clock_and_preserves_closed_state(self):
        instant = datetime(2026, 12, 5, 2, tzinfo=timezone.utc)
        self.store._clock = lambda: instant
        self.store._offset = lambda _: timedelta(hours=8)
        self.migrate()
        item = self.new_item()
        self.assertEqual(item['checklist'], [])
        key = item['id']
        result = self.change('checklist-add', id=key, text='  调整排班  ')
        entry, = result['items'][0]['checklist']
        self.assertEqual(entry, dict(id=entry['id'], text='调整排班', done=False, at='2026-12-05T10:00:00+08:00'))
        self.assertTrue(entry['id'])
        original = self.change('save', item=dict(item, status='已完成'))['items'][0]
        self.assertEqual(original['checklist'], [entry])
        noted = self.change('note', id=key, text='记录核对结果')['items'][0]
        previous_revision = self.request('/api/office')['revision']
        for done in (True, False):
            instant += timedelta(minutes=8)
            result = self.change('checklist-set', id=key, sub_id=entry['id'], done=done)
            self.assertEqual(result['revision'], previous_revision+1)
            previous_revision = result['revision']
            unit = result['items'][0]
            self.assertEqual(unit['checklist'], [dict(entry, done=done, at=self.store.timestamp())])
            for field in ('status', 'completed_at', 'notes'):
                self.assertEqual(unit[field], noted[field])
        result = self.change('checklist-delete', id=key, sub_id=entry['id'])
        self.assertEqual(result['revision'], previous_revision+1)
        self.assertEqual(self.request('/api/office/work-items')['items'][0]['checklist'], [])
        added = self.change('checklist-add', id=key, text='补记归档交接')
        self.assertEqual(added['revision'], result['revision']+1)
        self.assertEqual(added['items'][0]['completed_at'], original['completed_at'])

    def test_limits_types_and_conflicts_are_atomic(self):
        self.migrate()
        entry = dict(id='001', text='文'*120, done=False, at='2026-12-01T09:00:00+08:00')
        entries = [dict(entry, id=str(i)) for i in range(49)]
        item = self.new_item(checklist=entries)
        key = item['id']
        for text in (' ', '文'*121, 1):
            self.reject(400, self.change, 'checklist-add', id=key, text=text)
        result = self.change('checklist-add', id=key, text=entry['text'])
        self.assertEqual(len(result['items'][0]['checklist']), 50)
        self.reject(400, self.change, 'checklist-add', id=key, text='超限')
        for value in ('false', 0, 1, None):
            self.reject(400, self.change, 'checklist-set', id=key, sub_id='0', done=value)
        self.reject(400, self.change, 'checklist-delete', id=key, sub_id='不存在')
        self.reject(400, self.change, 'checklist-add', id='不存在', text='子项')
        self.reject(409, self.change, 'checklist-set', id=key, sub_id='0', done=True, revision=result['revision']-1)
        for invalid in (None, {}, [entry, entry], [dict(entry,id='')], [dict(entry,text='  ')],
                        [dict(entry,done=0)], [dict(entry,at='无效')], [dict(entry,at='2026-12-01')], entries+[entry,entry]):
            self.reject(400, self.new_item, checklist=invalid)
        self.assertEqual(self.request('/api/office'), {k:v for k,v in result.items() if k!='item_id'})

    def test_two_writers_at_one_revision_have_one_winner(self):
        self.migrate()
        key = self.new_item()['id']
        office = Office(self.store)
        version = office.read()['revision']
        def submit(text):
            try:
                office.change(dict(action='checklist-add', revision=version, id=key, text=text))
                return True
            except Conflict:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(submit, ('甲','乙'))), [False,True])
        actual = office.read()
        self.assertEqual(actual['revision'], version+1)
        self.assertEqual(len(actual['items'][0]['checklist']), 1)
        self.assertEqual(actual['items'][0]['status'], '待处理')

    def test_unmigrated_backup_restores_both_missing_and_populated_checklists(self):
        base = dict(kind='tasks',status='进行中',priority='中',date='2026-12-05')
        first = self.change('save',item=dict(base,title='合成旧事项'))['items'][0]
        entry = dict(id='007',text='核对旧档',done=True,at='2026-12-01T08:00:00+08:00')
        self.change('save',item=dict(base,title='合成带清单事项',checklist=[entry]))
        first.pop('checklist',None)
        with self.store.connect() as c:
            c.execute('UPDATE office_items SET payload=? WHERE id=?',(json.dumps(first),first['id']))
        backup = self.request('/api/backup', {})['name']
        self.change('checklist-add',id=first['id'],text='临时改动')
        encoded = base64.b64encode(self.request('/api/backup/download?name='+backup)).decode('ascii')
        self.request('/api/restore',dict(file=encoded))
        view = self.request('/api/office/work-items')
        self.assertTrue(view['requires_migration'])
        self.assertEqual([row['checklist'] for row in view['items']], [[],[entry]])
        with self.store.connect() as c:
            stored = json.loads(c.execute('SELECT payload FROM office_items WHERE id=?',(first['id'],)).fetchone()[0])
        self.assertNotIn('checklist', stored)

    def test_legacy_import_and_full_restore_preserve_receipts_files_and_checklist(self):
        alpha, beta = self.store.apply([dict(entity='departments', effective='2026-01-01',
            data=dict(name=name, category='临床', status='启用')) for name in ('合成甲科','合成乙科')])['ids']
        stamp = '2026-12-01T08:00:00+08:00'
        entry = dict(id='001', text='核对回执', done=True, at=stamp)
        old = dict(id='old', kind='collections', title='合成旧催收', priority='中', date='2026-12-05',
                   status='待反馈', targets=[alpha,beta], received={alpha:stamp}, notes=[dict(text='已转交',at=stamp)])
        other = dict(old, id='other', checklist=[entry])
        package = dict(version=1, items=[old,other])
        self.change('import', backup=package)
        self.migrate()
        with self.store.connect() as c:
            payload = json.loads(c.execute("SELECT payload FROM office_items WHERE id='old'").fetchone()[0])
            payload.pop('checklist', None)
            payload['legacy_extra'] = '保留原样'
            c.execute("UPDATE office_items SET payload=? WHERE id='old'", (json.dumps(payload,ensure_ascii=False),))
            original_other = c.execute("SELECT payload FROM office_items WHERE id='other'").fetchone()[0]
        old_view, other_view = self.request('/api/office/work-items')['items']
        self.assertEqual(old_view.get('checklist',[]), [])
        self.assertEqual(other_view['checklist'], [entry])
        preview_body = dict(revision=self.request('/api/office')['revision'], backup=package)
        preview = self.request('/api/office/import/preview', preview_body)
        self.assertEqual(preview['report']['skipped'], 2)
        invalid = dict(version=1, items=[dict(other,id='bad',checklist=[dict(entry,done=1)])])
        self.assertTrue(self.request('/api/office/import/preview', dict(preview_body,backup=invalid))['report']['blocked'])
        self.reject(400, self.change, 'import', backup=invalid)
        interval = '/api/office/work-items/summary?start=2026-12-01&end=2026-12-31'
        indicators = self.request(interval)['indicators']
        raw_file = b'synthetic checklist attachment'
        self.change('upload',id='old',name='fixture.txt',reported='2026-12-05',file=base64.b64encode(raw_file).decode('ascii'))
        result = self.change('checklist-add',id='old',text='新的内部子项')
        made = result['items'][0]
        self.assertEqual({k:v for k,v in made.items() if k!='checklist'}, payload)
        self.assertEqual(self.request(interval)['indicators'], indicators)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT payload FROM office_items WHERE id='other'").fetchone()[0], original_other)
        name = self.request('/api/backup', {})['name']
        backup = self.request('/api/backup/download?name='+name)
        self.change('checklist-delete', id='old', sub_id=made['checklist'][0]['id'])
        self.request('/api/restore',dict(file=base64.b64encode(backup).decode('ascii')))
        self.assertEqual(self.request('/api/office'), result)
        self.assertEqual(self.request('/api/office/file?id='+result['files'][0]['id']),raw_file)
        with sqlite3.connect(self.server.backups/name, factory=ClosingConnection) as c:
            payload['checklist'] = [dict(entry, at='非法时间')]
            c.execute("UPDATE office_items SET payload=? WHERE id='old'", (json.dumps(payload),))
        broken = (self.server.backups/name).read_bytes()
        self.reject(400,self.request,'/api/restore',dict(file=base64.b64encode(broken).decode('ascii')))
        self.assertEqual(self.request('/api/office'), result)
