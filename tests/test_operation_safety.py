"""Backup publication and date-effective contact export on isolated SQLite files."""
import base64
import hashlib
import io
import json
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from openpyxl import load_workbook
import test_http
from medical_admin.attachments import Attachments
from medical_admin.db import Store, ClosingConnection, ValidationError
from medical_admin.office import Office


def archive_file(store):
    office = Office(store)
    item = dict(kind='tasks', title='合成通知', status='进行中', priority='中', date='2026-12-10')
    saved = office.change(dict(action='save', item=item, revision=office.read()['revision']))
    saved = office.change(dict(action='upload', id=saved['items'][0]['id'], revision=saved['revision'],
                               name='核对.txt', note='原件', reported='2026-12-10',
                               file=base64.b64encode(b'synthetic notification').decode()))
    return saved['files'][0]['id']


class DailyBackup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / 'source.sqlite3')
        self.folder = Path(temp.name) / 'backups'
        self.folder.mkdir()
        self.path = self.folder / f'daily-{date.today()}.sqlite3'
        archive_file(self.store)

    def test_rebuilds_empty_truncated_and_wrong_schema_keeps_valid_snapshot(self):
        for content in (b'', b'SQLite format 3\x00' + bytes(120), b'non database'):
            with self.subTest(size=len(content)):
                self.path.write_bytes(content)
                self.store.daily_backup(self.folder)
                self.assertGreater(self.path.stat().st_size, len(content))
                with sqlite3.connect(self.path, factory=ClosingConnection) as db:
                    self.assertEqual(db.execute('SELECT content FROM office_files').fetchone()[0],
                                     b'synthetic notification')
        self.path.write_bytes(self.store.backup(self.folder).read_bytes())
        with sqlite3.connect(self.path, factory=ClosingConnection) as db:
            db.execute("UPDATE meta SET value='0' WHERE key='schema'")
        self.store.daily_backup(self.folder)
        with sqlite3.connect(self.path, factory=ClosingConnection) as db:
            self.assertEqual(db.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0], '4')
        before = self.path.read_bytes()
        archive_file(self.store)
        self.store.daily_backup(self.folder)
        self.assertEqual(self.path.read_bytes(), before)

    def test_sqlite_integrity_alone_does_not_make_unsupported_data_restorable(self):
        self.store.apply([dict(entity='departments',effective='2026-01-01',
                               data=dict(name='合成检查科',category='临床',status='启用'))])
        for sql in ("INSERT INTO meta VALUES('office_schema_version','1')",
                    "UPDATE versions SET payload='not-json'",
                    "UPDATE sqlite_sequence SET seq=0 WHERE name='audit'",
                    "ALTER TABLE office_files RENAME COLUMN uploaded TO missing_field"):
            with self.subTest(sql=sql):
                self.store.backup(self.folder,self.path.name)
                with sqlite3.connect(self.path, factory=ClosingConnection) as db:
                    db.execute(sql)
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertFalse(self.store.valid_backup(self.path))
                self.store.daily_backup(self.folder)
                self.assertTrue(self.store.valid_backup(self.path))

    def test_replay_checks_superseded_dates_and_office_references_before_publication(self):
        department = dict(name='合成检查科', category='临床', status='启用')
        key = self.store.apply([dict(entity='departments', effective='2026-01-01',
                                     data=department)])['ids'][0]
        self.store.apply([dict(entity='departments', id=key, effective='2026-02-01',
                               data=dict(department, name='合成检查二科'))])
        for issue in ('missing-name', 'missing-parent', 'orphan-task', 'invalid-file-date'):
            with self.subTest(issue=issue):
                self.store.backup(self.folder, self.path.name)
                with sqlite3.connect(self.path, factory=ClosingConnection) as db:
                    if issue == 'invalid-file-date':
                        db.execute("UPDATE office_files SET reported='bad'")
                    elif issue == 'orphan-task':
                        row = json.loads(db.execute('SELECT payload FROM office_items').fetchone()[0])
                        db.execute('UPDATE office_items SET payload=?', (json.dumps(dict(row, parent='absent')),))
                    else:
                        row = {} if issue == 'missing-name' else dict(department, parent='absent')
                        db.execute("UPDATE versions SET payload=? WHERE effective='2026-01-01'", (json.dumps(row),))
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertFalse(self.store.valid_backup(self.path))
                self.store.daily_backup(self.folder)
                self.assertTrue(self.store.valid_backup(self.path))

    def test_invalid_early_record_releases_unpublished_copy_and_keeps_previous_file(self):
        saved = self.store.backup(self.folder)
        previous = saved.read_bytes()
        for day in ('01', '02', '03', '04'):
            self.store.apply([dict(entity='departments', effective='2026-01-'+day,
                                   data=dict(name='合成科室'+day, category='临床', status='启用'))])
        with self.store.connect() as db:
            db.execute("UPDATE versions SET payload='{}' WHERE effective='2026-01-01'")
        with self.assertRaises(ValidationError):
            self.store.backup(self.folder, saved.name)
        self.assertEqual(saved.read_bytes(), previous)
        self.assertEqual(list(self.folder.iterdir()), [saved])

    def test_unreadable_daily_is_never_replaced_on_transient_failure(self):
        self.store.daily_backup(self.folder)
        before=self.path.read_bytes()
        archive_file(self.store)
        check=self.store.check_backup
        def interrupted(path):
            if path==self.path:
                raise PermissionError('暂时无法打开')
            return check(path)
        fresh=Store(self.store.path)
        with patch.object(fresh,'check_backup',side_effect=interrupted):
            self.assertFalse(fresh.valid_backup(self.path))
            with self.assertRaises(PermissionError):
                fresh.daily_backup(self.folder)
        self.assertEqual(self.path.read_bytes(),before)

    def test_after_validation_attachment_corruption_is_detected_same_day(self):
        self.store.daily_backup(self.folder)
        with sqlite3.connect(self.path, factory=ClosingConnection) as db:
            db.execute('UPDATE office_files SET content=?', (b'X' * len(b'synthetic notification'),))
        self.store.daily_backup(self.folder)
        with sqlite3.connect(self.path, factory=ClosingConnection) as db:
            content, digest = db.execute('SELECT content,sha256 FROM office_files').fetchone()
            self.assertEqual(content, b'synthetic notification')
            self.assertEqual(digest, hashlib.sha256(content).hexdigest())

    def test_interruption_and_full_disk_cannot_publish_partial_or_prune_previous(self):
        previous = self.store.backup(self.folder, 'daily-2000-01-01.sqlite3')
        before = previous.read_bytes()
        for failure in (InterruptedError('中断'), sqlite3.OperationalError('database or disk is full')):
            with self.subTest(failure=failure), patch.object(ClosingConnection, 'backup', side_effect=failure):
                with self.assertRaises((OSError, sqlite3.DatabaseError, ValidationError)):
                    self.store.daily_backup(self.folder)
                self.assertEqual(previous.read_bytes(), before)
                self.assertFalse(self.path.exists())
                self.assertEqual(list(self.folder.iterdir()), [previous])
        self.store.daily_backup(self.folder)
        self.assertTrue(self.path.is_file())

    def test_invalid_attachment_in_source_does_not_replace_last_good_copy(self):
        original = self.store.backup(self.folder, 'manual-test.sqlite3')
        before = original.read_bytes()
        with self.store.connect() as db:
            db.execute("UPDATE office_files SET sha256='broken'")
        with self.assertRaises(ValidationError):
            self.store.backup(self.folder, original.name)
        self.assertEqual(original.read_bytes(), before)
        self.assertEqual(list(self.folder.iterdir()), [original])

    def test_thirty_valid_days_kept_despite_damaged_and_manual_files(self):
        for days in range(1, 31):
            self.store.backup(self.folder, f'daily-{date.today()-timedelta(days=days)}.sqlite3')
        broken = self.folder / f'daily-{date.today()+timedelta(days=1)}.sqlite3'
        broken.write_bytes(b'bad')
        manual = self.store.backup(self.folder)
        self.store.daily_backup(self.folder)
        self.assertTrue(manual.is_file())
        self.assertEqual(len([p for p in self.folder.glob('daily-*.sqlite3') if p != broken]), 30)
        self.assertTrue((self.folder / f'daily-{date.today()-timedelta(days=29)}.sqlite3').is_file())


class BackupAndContactsHTTP(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def test_legacy_inactive_links_are_archived_but_never_bypass_restore_rules(self):
        from tools.make_fixture_db import build
        legacy, ids = build(Path(self.temp.name) / 'historical')
        folder = legacy.path.parent / 'snapshots'
        legacy.daily_backup(folder)
        saved = next(folder.glob('daily-*.sqlite3'))
        with sqlite3.connect(saved, factory=ClosingConnection) as copy:
            payload = copy.execute("SELECT payload FROM versions WHERE entity='wards' AND id=?",
                                   (ids['disabled'],)).fetchone()[0]
            self.assertEqual(json.loads(payload)['status'], '停用')
        before = self.store.current('2026-12-01')
        with self.assertRaises(HTTPError) as rejected:
            self.request('/api/restore', dict(file=base64.b64encode(saved.read_bytes()).decode()))
        self.assertEqual(rejected.exception.code, 400)
        self.assertIn('病区已停用', json.loads(rejected.exception.read())['error'])
        self.assertEqual(self.store.current('2026-12-01'), before)

    def test_invalid_files_are_marked_and_rejected_even_on_direct_download(self):
        path = self.server.backups / 'daily-2010-01-01.sqlite3'
        path.write_bytes(b'broken')
        rows = self.request('/api/backups')
        self.assertFalse(next(row for row in rows if row['name'] == path.name).get('valid', True))
        with self.assertRaises(HTTPError) as caught:
            self.request('/api/backup/download?name=' + path.name)
        self.assertEqual(caught.exception.code, 400)

    def test_repaired_daily_restores_original_attachment_and_keeps_pre_restore_state(self):
        file_id = archive_file(self.store)
        path = next(self.server.backups.glob('daily-*.sqlite3'))
        path.write_bytes(b'')
        self.store.daily_backup(self.server.backups)
        raw = self.request('/api/backup/download?name=' + path.name)
        self.assertGreater(len(raw), 0)
        archive_file(self.store)
        result = self.request('/api/restore', dict(file=base64.b64encode(raw).decode()))
        restored = Attachments(self.store).get(file_id)
        self.assertEqual(restored['content'], b'synthetic notification')
        self.assertEqual(restored['sha256'], hashlib.sha256(b'synthetic notification').hexdigest())
        self.assertEqual(len(Office(self.store).read()['files']), 1)
        with sqlite3.connect(self.server.backups / result['before_restore'], factory=ClosingConnection) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM office_files').fetchone()[0], 2)

    def test_contacts_export_effective_status_distinct_from_original(self):
        def put(entity, data, day=1, identifier=None):
            return self.store.apply([dict(entity=entity, data=data, effective=f'2026-12-{day:02}',
                                          id=identifier)])['ids'][0]
        dept = put('departments', dict(name='合成科室', category='临床', status='启用'))
        row = dict(name='合成医生', employee_no='0001', department=dept, category='医生', phone='0123',
                   short_phone='0071', status='在职')
        person = put('people', row)
        contact = put('contacts', dict(name='合成医生', kind='个人', person=person, status='启用'))
        put('contacts', dict(name='总值班', kind='公用', department=dept, short_phone='0099', status='启用'))
        for day, status in enumerate(['在职', '退休', '退休返聘', '离职'], 1):
            if day > 1:
                put('people', dict(row, status=status), day, person)
            at = f'2026-12-{day:02}'
            with self.subTest(status=status):
                raw = self.request('/api/export?entity=contacts&date=' + at)
                book = load_workbook(io.BytesIO(raw), read_only=True)
                self.addCleanup(book.close)
                head, *rows = book.active.values
                self.assertIn('查看日状态', head)
                data = {r[0]: dict(zip(head, r)) for r in rows}
                effective = '启用' if day in (1, 3) else '停用'
                self.assertEqual(data['合成医生']['查看日状态'], effective)
                self.assertEqual(data['总值班']['查看日状态'], '启用')
                self.assertIn('0071', data['合成医生'].values())
                self.assertEqual(self.store.current(at)['contacts'][contact]['status'], '启用')
