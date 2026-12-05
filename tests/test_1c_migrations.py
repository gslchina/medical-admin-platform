"""Exercise migration backup, version markers and rollback using synthetic SQLite files."""
import base64
import errno
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
from threading import RLock
from types import SimpleNamespace
import unittest
import urllib.error
from unittest.mock import patch

from medical_admin.db import ClosingConnection, Conflict, Store, ValidationError
from medical_admin.office import Office
from medical_admin.server import Handler
import test_http


class MigrationTransactions(unittest.TestCase):
    def setUp(self):
        sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Store(sandbox / 'synthetic.sqlite3',
                           clock=lambda: datetime(2026, 11, 16, 4, tzinfo=timezone.utc),
                           offset=lambda instant: timedelta(hours=8))
        self.office = Office(self.store)
        result = self.office.change(dict(action='save', revision=0, item=dict(
            kind='tasks', title='合成迁移事项', date='2026-11-16', status='待处理', priority='中')))
        result = self.office.change(dict(action='upload', revision=result['revision'],
                                         id=result['items'][0]['id'], name='synthetic.txt',
                                         file=base64.b64encode(b'synthetic BLOB').decode('ascii')))
        self.before = result
        self.folder = sandbox / 'backups'

    def metadata(self):
        with self.store.connect() as connection:
            return (dict(connection.execute('SELECT key,value FROM meta')),
                    list(connection.execute("SELECT name FROM sqlite_master WHERE name='migration_log'")),
                    self.store.revision(connection))

    def test_independent_marker_checked_backup_and_repeat(self):
        from medical_admin.migrations import migrate_office, office_version
        self.assertEqual(self.metadata(), ({'schema': '4'}, [], self.before['revision']))
        self.assertEqual(self.office.read(), self.before)
        self.assertFalse(self.folder.exists())
        revision = self.before['revision']
        preview = migrate_office(self.store, revision, preview=True)
        self.assertEqual(preview, dict(version=1, revision=revision, requires_migration=True,
                                       summary=dict(checked=1, files=1)))
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.metadata(), ({'schema': '4'}, [], revision))
        result = migrate_office(self.store, revision)
        self.assertEqual(result['version'], 1)
        self.assertEqual(result['revision'], revision + 1)
        backup = self.folder / result['before_migration']
        with sqlite3.connect(backup, factory=ClosingConnection) as source:
            self.assertEqual(source.execute('PRAGMA integrity_check').fetchone(), ('ok',))
            self.assertIsNone(office_version(source))
            self.assertEqual(self.store.revision(source), revision)
            payload, digest = source.execute('SELECT content,sha256 FROM office_files').fetchone()
            self.assertEqual(payload, b'synthetic BLOB')
            self.assertEqual(hashlib.sha256(payload).hexdigest(), digest)
        with self.store.connect() as live:
            self.assertEqual(office_version(live), 1)
            self.assertEqual(live.execute('SELECT kind,version,created FROM migration_log').fetchall()[0][:],
                             ('office-schema', 1, '2026-11-16T12:00:00+08:00'))
            self.assertEqual(live.execute('SELECT created FROM audit ORDER BY seq DESC LIMIT 1').fetchone()[0],
                             '2026-11-16T12:00:00+08:00')
        self.assertEqual(migrate_office(self.store, revision + 1),
                         {'version': 1, 'revision': revision + 1})
        self.assertEqual(list(self.folder.glob('*.sqlite3')), [backup])
        self.assertEqual(self.office.read()['items'], self.before['items'])

    def test_backup_failure_does_not_start_migration(self):
        from medical_admin import migrations
        before = self.metadata()
        for failure in (OSError(errno.ENOSPC, 'synthetic disk full'),
                        ValidationError('合成备份完整性检查失败'), InterruptedError('synthetic stop')):
            with self.subTest(failure=type(failure).__name__):
                with patch.object(migrations, 'verify_backup', side_effect=failure):
                    with self.assertRaises(type(failure)):
                        migrations.migrate_office(self.store, self.before['revision'])
                self.assertEqual(self.metadata(), before)
                self.assertEqual(self.office.read(), self.before)
                self.assertEqual(list(self.folder.glob('*.sqlite3')), [])

    def test_changed_source_after_backup_requires_a_fresh_preview(self):
        from medical_admin import migrations
        verify = migrations.verify_backup
        with self.store.connect() as writer:
            writer.execute('PRAGMA journal_mode=WAL')
        def concurrent(backup, identity):
            verify(backup, identity)
            with self.store.connect() as writer:
                writer.execute("INSERT INTO meta VALUES ('unrelated','synthetic')")
        with patch.object(migrations, 'verify_backup', side_effect=concurrent):
            with self.assertRaises(Conflict):
                migrations.migrate_office(self.store, self.before['revision'])
        self.assertEqual(self.metadata(), ({'schema': '4', 'unrelated': 'synthetic'}, [], self.before['revision']))
        self.assertEqual(self.office.read(), self.before)

    def test_failures_after_data_marker_and_log_writes_roll_back(self):
        from medical_admin.migrations import log_migration, mark_office_version, run_migration
        before = self.metadata()
        for point in ('data', 'version', 'log'):
            with self.subTest(point=point):
                def write(c, plan, when, backup):
                    c.execute('DELETE FROM office_items')
                    if point == 'data':
                        raise RuntimeError(point)
                    mark_office_version(c, when, {'checked': 1})
                    if point == 'version':
                        raise RuntimeError(point)
                    log_migration(c, 'office-schema-test', 1, when, {'checked': 1})
                    raise RuntimeError(point)
                with self.assertRaisesRegex(RuntimeError, point):
                    run_migration(self.store, 'test', lambda c, when: {'in_scope': 1}, write)
                self.assertEqual(self.metadata(), before)
                self.assertEqual(self.office.read(), self.before)

    def test_future_office_marker_is_rejected_without_a_backup(self):
        from medical_admin.migrations import migrate_office
        with self.store.connect() as live:
            live.execute("INSERT INTO meta VALUES ('office_schema_version','2')")
        before = self.metadata()
        with self.assertRaisesRegex(ValidationError, '办公.*版本'):
            migrate_office(self.store, self.before['revision'])
        with self.assertRaisesRegex(ValidationError, '办公.*版本'):
            self.office.read()
        self.assertEqual(self.metadata(), before)
        self.assertFalse(self.folder.exists())


    def test_legacy_request_with_pre_restore_write_token_cannot_write_at_same_revision(self):
        baseline = self.office.read()
        body = json.dumps(dict(action='import', revision=baseline['revision'], backup=dict(
            version=1, items=[dict(id='SYN-003', kind='tasks', title='合成过期请求',
                                  date='2026-11-16', status='待处理', priority='中')]))).encode('utf-8')
        responses = []
        server = SimpleNamespace(token='before-restore', store=self.store, lock=RLock(),
                                 auth=None, backups=self.folder)
        def read_body(size):
            server.token = 'after-restore'
            return body
        request = SimpleNamespace(
            allowed=lambda: True, route=lambda: ('/api/office', {}), require_login=lambda: True,
            server=server, rfile=SimpleNamespace(read=read_body),
            headers={'X-App-Token': 'before-restore', 'Content-Length': str(len(body))},
            send=lambda code, result: responses.append(code),
        )
        Handler.do_POST(request)
        self.assertEqual(responses, [403])
        self.assertEqual(self.office.read(), baseline)

class MigrationRestore(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def test_complete_restore_copies_known_metadata_and_exact_revision(self):
        root = Path(self.temp.name)
        item = dict(kind='tasks', title='合成还原项', date='2026-11-16', status='待处理', priority='中')
        first = self.request('/api/office', dict(action='save', item=item, revision=0))
        first = self.request('/api/office', dict(
            action='upload', id=first['items'][0]['id'], revision=first['revision'],
            name='synthetic.txt', file=base64.b64encode(b'synthetic restore BLOB').decode('ascii')))
        self.request('/api/office/migrate', dict(revision=first['revision']))
        later = self.store.backup(root / 'backups', 'synthetic-after.sqlite3')
        with sqlite3.connect(later, factory=ClosingConnection) as source:
            source.execute("INSERT INTO meta VALUES ('unsupported_source_meta','ignore')")
        restored = self.request('/api/office')
        self.request('/api/office', dict(action='note', revision=restored['revision'],
                                         id=restored['items'][0]['id'], text='还原后应消失'))
        self.request('/api/restore', dict(file=base64.b64encode(later.read_bytes()).decode('ascii')))
        with self.store.connect() as live:
            self.assertEqual(live.execute("SELECT value FROM meta WHERE key='office_schema_version'").fetchone()[0], '1')
            self.assertEqual(live.execute("SELECT count(*) FROM migration_log").fetchone()[0], 1)
            self.assertIsNone(live.execute("SELECT value FROM meta WHERE key='unsupported_source_meta'").fetchone())
        self.assertEqual(self.request('/api/office'), restored)
        before = next((root / 'backups').glob('before-office-schema-*.sqlite3'))
        self.request('/api/restore', dict(file=base64.b64encode(before.read_bytes()).decode('ascii')))
        self.assertEqual(self.request('/api/office'), first)
        with self.store.connect() as live:
            self.assertIsNone(live.execute("SELECT value FROM meta WHERE key='office_schema_version'").fetchone())
            self.assertIsNone(live.execute("SELECT name FROM sqlite_master WHERE name='migration_log'").fetchone())
            content, digest = live.execute('SELECT content,sha256 FROM office_files').fetchone()
        self.assertEqual(content, b'synthetic restore BLOB')
        self.assertEqual(hashlib.sha256(content).hexdigest(), digest)

    def test_restore_rejects_marker_without_migration_log(self):
        baseline = self.request('/api/office')
        source = self.store.backup(self.server.backups, 'synthetic-incomplete.sqlite3')
        with sqlite3.connect(source, factory=ClosingConnection) as candidate:
            candidate.execute("INSERT INTO meta VALUES ('office_schema_version','1')")
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.request('/api/restore', dict(file=base64.b64encode(source.read_bytes()).decode('ascii')))
        with raised.exception as response:
            self.assertEqual(response.code, 400)
        self.assertEqual(self.request('/api/office'), baseline)

    def test_building_http_preview_and_same_revision_restore(self):
        building, = self.store.apply([dict(
            entity='buildings', effective='2026-11-16',
            data=dict(name='合成楼幢甲', floors=6, status='启用'))])['ids']
        ward, = self.store.apply([dict(
            entity='wards', effective='2026-11-16',
            data=dict(name='合成病区甲', building='合成楼幢甲', floor='2层', status='启用'))])['ids']
        version, = self.store.history('wards', ward)
        mappings = [dict(ward_id=ward, seq=version['seq'], effective=version['effective'],
                         source_name='合成楼幢甲', building_id=building)]
        payload = dict(mappings=mappings)
        path = '/api/buildings/migrate/preview'
        confirm_path = '/api/buildings/migrate/confirm'
        with self.assertRaises(urllib.error.HTTPError) as denied:
            self.request(path, payload, token=False)
        with denied.exception as response:
            self.assertEqual(response.code, 403)
        baseline = self.request('/api/state?date=2026-11-16')
        with patch.object(self.store, 'daily_backup', side_effect=AssertionError('preview invoked daily backup')):
            preview = self.request(path, payload)
        self.assertTrue(preview['ready'])
        self.assertEqual(self.request('/api/state?date=2026-11-16'), baseline)
        saved = self.store.backup(self.server.backups, 'synthetic-revision-v4.sqlite3')
        self.request('/api/restore', dict(file=base64.b64encode(saved.read_bytes()).decode('ascii')))
        self.assertEqual(self.request('/api/state?date=2026-11-16'), baseline)
        with self.assertRaises(urllib.error.HTTPError) as stale:
            self.request(confirm_path, dict(payload, confirmation=preview['confirmation']))
        with stale.exception as response:
            self.assertEqual(response.code, 409)
        preview = self.request(path, payload)
        changed = self.request(confirm_path, dict(payload, confirmation=preview['confirmation']))
        self.assertTrue(changed['changed'])
        self.assertEqual(changed['schema'], '5')
        self.assertEqual(changed['revision'], baseline['revision'] + 1)
        active, = self.request('/api/state?date=2026-11-16')['data']['wards']
        self.assertEqual((active['building'], active['building_id']), ('合成楼幢甲', building))
