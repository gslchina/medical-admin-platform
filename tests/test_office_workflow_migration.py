"""Synthetic additive office migration and restoration invariants."""
import errno
import hashlib
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from medical_admin import migrations
from medical_admin.attachments import Attachments
from medical_admin.db import ClosingConnection, Conflict, Store, ValidationError


class OfficeWorkflowMigration(unittest.TestCase):
    def setUp(self):
        self.sandbox = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.sandbox / 'backups'
        self.store = self.create_store('synthetic-workflow.sqlite3')
        self.department = self.store.apply([dict(
            entity='departments', effective='2026-01-01',
            data=dict(name='合成科室', category='临床', status='启用'),
        )])['ids'][0]
        self.ids = [f'O-SYN-{index:03}' for index in range(1, 10)]
        self.seed(self.store)

    def create_store(self, filename):
        return Store(self.sandbox / filename,
                     clock=lambda: datetime(2026, 11, 26, 4, tzinfo=timezone.utc),
                     offset=lambda instant: timedelta(hours=8))

    def seed(self, store):
        with store.connect() as connection:
            connection.execute('CREATE TABLE office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            for index, identifier in enumerate(self.ids):
                item = dict(id=identifier, kind='tasks', title=f'合成事项 {index + 1}',
                            date='2026-11-30', status='进行中', priority='中',
                            dept='旧文字  ', notes=[dict(text=f'旧备注 {index + 1}',
                                                       at='2026-11-25T11:05:00')],
                            completed_at='', parent=self.ids[index - 1] if index else '')
                if index == 0:
                    item.update(kind='collections', targets=[self.department],
                                received={self.department: '2026-11-26T11:00:00+08:00'})
                connection.execute('INSERT INTO office_items VALUES (?,?)',
                                   (identifier, json.dumps(item, ensure_ascii=False, indent=1)))
            Attachments.create(connection)
            for version in (1, 2):
                content = f'synthetic file version {version}'.encode('ascii')
                file_id = f'F-SYN-{version}'
                connection.execute('INSERT INTO office_files VALUES (?,?,?,?,?,?,?,?,?,?,?)', (
                    file_id, self.ids[0], self.department, 'synthetic.txt', f'合成版本 {version}',
                    '2026-11-26', f'2026-11-26T11:0{version}:00+08:00', 'text/plain',
                    len(content), hashlib.sha256(content).hexdigest(), content,
                ))

    def revision(self):
        with self.store.connect() as connection:
            return self.store.revision(connection)

    def business_data(self, connection):
        items = connection.execute('SELECT id,CAST(payload AS BLOB) FROM office_items ORDER BY rowid')
        files = connection.execute('SELECT * FROM office_files ORDER BY id')
        return [tuple(row) for row in items], [tuple(row) for row in files]

    def dump(self):
        with self.store.connect() as connection:
            return tuple(connection.iterdump())

    def test_migration_and_backup_preserve_nine_legacy_rows_and_versioned_attachment_bytes(self):
        revision = self.revision()
        before = self.dump()
        with self.store.connect() as connection:
            originals = self.business_data(connection)
            self.assertIsNone(migrations.office_workflow_version(connection))
        expected_ids = self.ids
        self.assertEqual([identifier for identifier, payload in originals[0]
                          if json.loads(payload)['status'] == '进行中'], expected_ids)
        preview = migrations.migrate_office_workflow(self.store, revision, folder=self.folder, preview=True)
        self.assertEqual(preview, dict(version=1, revision=revision, requires_migration=True,
                                       summary=dict(checked=9, files=2)))
        self.assertEqual(self.dump(), before)
        self.assertFalse(self.folder.exists())

        result = migrations.migrate_office_workflow(self.store, revision, folder=self.folder)
        self.assertEqual(result['version'], 1)
        self.assertEqual(result['revision'], revision + 1)
        backup = self.folder / result['before_migration']
        with sqlite3.connect(backup, factory=ClosingConnection) as candidate:
            self.assertEqual(candidate.execute('PRAGMA integrity_check').fetchone(), ('ok',))
            self.assertEqual(self.business_data(candidate), originals)
            self.assertEqual(self.store.revision(candidate), revision)
            self.assertIsNone(migrations.office_workflow_version(candidate))
        with self.store.connect() as connection:
            self.assertEqual(self.business_data(connection), originals)
            self.assertIsNone(migrations.office_version(connection))
            self.assertEqual(migrations.office_workflow_version(connection), 1)
            self.assertEqual(connection.execute('SELECT count(*) FROM office_work_item_dates').fetchone()[0], 0)
            self.assertEqual([tuple(row) for row in connection.execute(
                'SELECT kind,version,created FROM migration_log')], [
                ('office-workflow', 1, '2026-11-26T12:00:00+08:00')])
        self.assertEqual(migrations.migrate_office_workflow(self.store, revision + 1, folder=self.folder),
                         dict(version=1, revision=revision + 1))
        self.assertEqual(set(self.folder.glob('*.sqlite3')), {backup})
        with self.assertRaises(Conflict):
            migrations.migrate_office_workflow(self.store, revision, folder=self.folder)

    def test_independent_v1_office_marker_is_preserved(self):
        revision = migrations.migrate_office(self.store, self.revision(), folder=self.folder)['revision']
        migrations.migrate_office_workflow(self.store, revision, folder=self.folder)
        with self.store.connect() as connection:
            self.assertEqual(migrations.office_version(connection), 1)
            self.assertEqual(migrations.office_workflow_version(connection), 1)
            self.assertEqual({tuple(row) for row in connection.execute(
                'SELECT kind,version FROM migration_log')}, {('office-schema', 1), ('office-workflow', 1)})

    def test_failed_validation_backup_and_transaction_leave_old_state_unchanged(self):
        revision = self.revision()
        before = self.dump()
        for error in (OSError(errno.ENOSPC, 'synthetic disk full'), InterruptedError('synthetic stop')):
            with self.subTest(error=type(error).__name__):
                with patch.object(migrations, 'verify_backup', side_effect=error):
                    with self.assertRaises(type(error)):
                        migrations.migrate_office_workflow(self.store, revision, folder=self.folder)
                self.assertEqual(self.dump(), before)
                self.assertEqual(list(self.folder.glob('*.sqlite3')), [])

        with patch.object(migrations, 'log_migration', side_effect=RuntimeError('synthetic rollback')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic rollback'):
                migrations.migrate_office_workflow(self.store, revision, folder=self.folder)
        self.assertEqual(self.dump(), before)
        self.assertEqual(len(list(self.folder.glob('*.sqlite3'))), 1)

    def test_broken_identity_and_unverified_attachment_block_before_backup(self):
        revision = self.revision()
        with self.store.connect() as connection:
            connection.execute('UPDATE office_items SET id=? WHERE id=?', ('UNMATCHED', self.ids[0]))
        before = self.dump()
        with self.assertRaises(ValidationError):
            migrations.migrate_office_workflow(self.store, revision, folder=self.folder)
        self.assertEqual(self.dump(), before)
        self.assertFalse(self.folder.exists())
        with self.store.connect() as connection:
            connection.execute('UPDATE office_items SET id=? WHERE id=?', (self.ids[0], 'UNMATCHED'))
            connection.execute("UPDATE office_files SET sha256='wrong' WHERE id='F-SYN-1'")
        before = self.dump()
        with self.assertRaises(ValidationError):
            migrations.migrate_office_workflow(self.store, revision, folder=self.folder)
        self.assertEqual(self.dump(), before)
        self.assertFalse(self.folder.exists())

    def test_restore_rejects_invalid_dates_and_removes_side_table_when_rolling_back(self):
        migrated = migrations.migrate_office_workflow(self.store, self.revision(), folder=self.folder)
        legacy = self.folder / migrated['before_migration']
        restored = self.create_store('synthetic-restored.sqlite3')
        self.seed(restored)
        aware = '2026-11-26T12:30:00+08:00'
        with self.store.connect() as source:
            source.execute('INSERT INTO office_work_item_dates VALUES (?,?)', (self.ids[0], aware))
        for identifier, stamp in [('ORPHAN', aware), (self.ids[1], '2026-11-26T12:30:00')]:
            with self.subTest(identifier=identifier, stamp=stamp):
                with self.store.connect() as source:
                    source.execute('INSERT INTO office_work_item_dates VALUES (?,?)', (identifier, stamp))
                with self.assertRaises(ValidationError):
                    with self.store.connect() as source, restored.connect() as destination:
                        destination.execute('BEGIN IMMEDIATE')
                        migrations.restore_migration_metadata(source, destination)
                with restored.connect() as destination:
                    self.assertIsNone(migrations.office_workflow_version(destination))
                with self.store.connect() as source:
                    source.execute('DELETE FROM office_work_item_dates WHERE item=?', (identifier,))

        with self.store.connect() as source, restored.connect() as destination:
            destination.execute('BEGIN IMMEDIATE')
            migrations.restore_migration_metadata(source, destination)
            self.assertEqual(migrations.office_workflow_version(destination), 1)
            self.assertEqual([tuple(row) for row in destination.execute(
                'SELECT item,created_at FROM office_work_item_dates')], [(self.ids[0], aware)])
        with sqlite3.connect(legacy, factory=ClosingConnection) as source, restored.connect() as destination:
            source.row_factory = sqlite3.Row
            destination.execute('BEGIN IMMEDIATE')
            migrations.restore_migration_metadata(source, destination)
            self.assertIsNone(migrations.office_workflow_version(destination))
            self.assertFalse(migrations.table_exists(destination, 'office_work_item_dates'))


if __name__ == '__main__':
    unittest.main()
