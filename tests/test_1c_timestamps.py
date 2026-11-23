"""Write timestamps and office month facts through the real temporary stores."""
import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from medical_admin.db import Conflict, Store
from medical_admin.office import Office


class LocalTimestamps(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.start = datetime(2026, 11, 30, 15, 59, 57, tzinfo=timezone.utc)
        self.calls = 0

    def clock(self):
        self.calls += 1
        return self.start + timedelta(seconds=self.calls)

    def create_store(self, hours=8, minutes=0):
        return Store(self.temp / 'timestamps.sqlite3', clock=self.clock,
                     offset=lambda instant: timedelta(hours=hours, minutes=minutes))

    def audit(self, store):
        with store.connect() as connection:
            return connection.execute('SELECT created FROM audit ORDER BY seq DESC LIMIT 1').fetchone()[0]

    def change(self, office, action, **fields):
        return office.change(dict(action=action, revision=office.read()['revision'], **fields))

    def test_medical_batch_and_audit_share_one_local_timestamp(self):
        store = Store(self.temp / 'default.sqlite3')
        result = store.apply([dict(entity='departments', effective='2026-11-01',
                                  data=dict(name='合成科室', category='临床', status='启用'))])
        created = store.history('departments', result['ids'][0])[0]['created']
        self.assertIsNotNone(datetime.fromisoformat(created).utcoffset())

        store = self.create_store(-3, -30)
        changes = [
            dict(entity='departments', effective='2026-11-01',
                 data=dict(name=name, category='临床', status='启用'))
            for name in ('合成甲', '合成乙')
        ]
        result = store.apply(changes)
        self.assertEqual(self.calls, 1)
        for identifier in result['ids']:
            version = store.history('departments', identifier)[0]
            self.assertEqual(version['created'], '2026-11-30T12:29:58-03:30')
            self.assertEqual(version['effective'], '2026-11-01')
        self.assertEqual(self.audit(store), '2026-11-30T12:29:58-03:30')
        store.undo_batch(result['batch'], result['revision'])
        self.assertEqual(self.calls, 2)
        self.assertEqual(self.audit(store), '2026-11-30T12:29:59-03:30')

    def test_office_receipt_upload_note_and_completion_use_the_transaction_time(self):
        store = self.create_store()
        department = store.apply([dict(
            entity='departments', effective='2026-11-01',
            data=dict(name='合成科室', category='临床', status='启用'),
        )])['ids'][0]
        office = Office(store)
        created = self.change(office, 'save', item=dict(
            kind='collections', status='进行中', date='2026-11-30', title='合成材料',
            priority='中', targets=[department],
        ))
        item_id = created['items'][0]['id']
        self.assertEqual(created['completed_months'], {item_id: None})
        note = self.change(office, 'note', id=item_id, text='合成进度')
        self.assertEqual(note['items'][0]['notes'][0]['at'], '2026-12-01T00:00:00+08:00')
        self.assertEqual(self.audit(store), note['items'][0]['notes'][0]['at'])
        uploaded = self.change(office, 'upload', id=item_id, department=department,
                               name='合成附件.txt', reported='2026-11-30', received=True,
                               file=base64.b64encode(b'synthetic').decode('ascii'))
        file = uploaded['files'][0]
        self.assertEqual(file['uploaded'], '2026-12-01T00:00:01+08:00')
        self.assertEqual(file['uploaded'], uploaded['items'][0]['received'][department])
        self.assertEqual(file['uploaded'], self.audit(store))
        self.assertEqual(file['reported'], '2026-11-30')
        self.assertEqual(office.read(), uploaded)
        with self.assertRaises(Conflict):
            office.change(dict(action='receive', revision=note['revision'], id=item_id, department=department))
        self.assertEqual(office.read(), uploaded)
        self.assertEqual(self.calls, 4)

        completed = self.change(office, 'save', item=dict(uploaded['items'][0], status='已完成'))
        completed_at = completed['items'][0]['completed_at']
        self.assertEqual(completed_at, '2026-12-01T00:00:02+08:00')
        self.assertEqual(completed_at, self.audit(store))
        self.assertEqual(completed['completed_months'], {item_id: '2026-12'})
        deleted = self.change(office, 'file-delete', file_id=file['id'])
        self.assertEqual(deleted['completed_months'], completed['completed_months'])
        self.assertEqual(deleted['files'], [])
        self.assertEqual(self.audit(store), '2026-12-01T00:00:03+08:00')
        edited = self.change(office, 'save', item=dict(deleted['items'][0], title='合成修订'))
        self.assertEqual(edited['items'][0]['completed_at'], completed_at)
        reopened = self.change(office, 'save', item=dict(edited['items'][0], status='进行中'))
        self.assertEqual(reopened['items'][0]['completed_at'], '')
        self.assertEqual(reopened['completed_months'], {item_id: None})
        completed_again = self.change(office, 'save', item=dict(reopened['items'][0], status='已完成'))
        self.assertEqual(completed_again['items'][0]['completed_at'], '2026-12-01T00:00:06+08:00')
        self.assertEqual(office.read(), completed_again)

    def test_import_retains_original_text_and_preview_envelope(self):
        store = self.create_store()
        office = Office(store)
        timestamps = {
            'naive': ('2026-11-30T23:30:00', '2026-11'),
            'offset': ('2026-11-30T16:15:00+00:00', '2026-12'),
            'year': ('2027-01-01T00:15:00+14:00', '2026-12'),
            'negative': ('2026-11-30T16:30:00-03:30', '2026-12'),
            'missing': ('', None),
        }
        backup = dict(version=1, items=[
            dict(id=identifier, completed_at=stamp, date='2026-11-30',
                 kind='tasks', title='合成事项', priority='中', status='已完成')
            for identifier, (stamp, _) in timestamps.items()
        ])
        preview = self.change(office, 'preview', backup=backup)
        self.assertEqual(set(preview), {'count', 'added', 'matched', 'items', 'revision'})
        self.assertEqual(self.calls, 0)
        imported = self.change(office, 'import', backup=backup)
        self.assertEqual(imported['completed_months'], {key: month for key, (_, month) in timestamps.items()})
        self.assertEqual({item['id']: item['completed_at'] for item in imported['items']},
                         {key: stamp for key, (stamp, _) in timestamps.items()})
        self.assertEqual(office.read(), imported)
