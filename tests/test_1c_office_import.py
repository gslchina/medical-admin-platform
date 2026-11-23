"""Exercise the version-one office import through an isolated HTTP server."""
import base64
import json
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import test_http
from medical_admin.office import Office


PREVIEW = '/api/office/import/preview'
CONFIRM = '/api/office/import/confirm'


class OfficeImport(unittest.TestCase):
    request = test_http.HttpWorkflow.request
    tearDown = test_http.HttpWorkflow.tearDown

    def setUp(self):
        test_http.HttpWorkflow.setUp(self)
        self.instant = datetime(2026, 11, 30, 15, 30, tzinfo=timezone.utc)
        self.store._clock = lambda: self.instant
        self.store._offset = lambda instant: timedelta(hours=8)
        self.office = Office(self.store)

    def row(self, identifier, **fields):
        return dict(dict(id=identifier, kind='tasks', title='合成迁入事项',
                         date='2026-11-30', status='待处理', priority='中'), **fields)

    def payload(self, *rows, **fields):
        return dict(dict(backup=dict(version=1, items=list(rows)),
                         revision=self.office.read()['revision']), **fields)

    def backups(self):
        return set(self.server.backups.glob('*.sqlite3'))

    def dump(self):
        with self.store.connect() as connection:
            return tuple(connection.iterdump())

    def error(self, status, path, body, **options):
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.request(path, body, **options)
        with raised.exception as response:
            self.assertEqual(response.code, status)

    def confirm(self, body, preview):
        return self.request(CONFIRM, dict(body, preview_token=preview['preview_token']))

    def department(self, name, status='启用'):
        return self.store.apply([dict(
            entity='departments', effective='2026-01-01',
            data=dict(name=name, category='临床', status=status),
        )])['ids'][0]

    def test_preview_is_authorized_and_read_only_on_both_routes(self):
        before = self.dump()
        backups = self.backups()
        body = self.payload(self.row('0001', dept='旧科室原文', status='已完成'))
        with patch.object(self.store, 'daily_backup') as daily_backup:
            self.error(403, PREVIEW, body, token=False)
            result = self.request(PREVIEW, body)
            legacy = self.request('/api/office', dict(body, action='preview'))
        daily_backup.assert_not_called()
        self.assertTrue(result['preview_token'])
        self.assertEqual(result['report']['pending'], 1)
        self.assertFalse(result['report']['attachments_included'])
        self.assertEqual(result['items'][0]['dept'], '旧科室原文')
        self.assertEqual(result['items'][0]['department'], '')
        self.assertEqual(result['items'][0]['owner'], '')
        self.assertEqual(result['items'][0]['completed_at'], '')
        self.assertEqual(result['items'][0]['notes'], [])
        self.assertEqual(result['items'][0]['received'], {})
        self.assertEqual(set(legacy), {'count', 'added', 'matched', 'items', 'revision'})
        self.assertEqual(legacy['items'], result['items'])
        self.assertEqual(self.dump(), before)
        self.assertEqual(self.backups(), backups)

    def test_confirm_is_bound_to_source_mapping_revision_and_local_day(self):
        department = self.department('合成甲')
        body = self.payload(self.row('ID-A', dept='旧科室原文'))
        preview = self.request(PREVIEW, body)
        token = preview['preview_token']
        backups = self.backups()
        before = self.dump()
        changed = self.payload(self.row('ID-A', dept='旧科室原文', title='改动的来源'))
        self.error(409, CONFIRM, dict(changed, preview_token=token))
        self.error(409, CONFIRM, dict(body, preview_token=token,
                                      mappings={'ID-A': {'department': department}}))
        self.error(409, CONFIRM, body)
        self.instant += timedelta(hours=1)
        self.error(409, CONFIRM, dict(body, preview_token=token))
        self.assertEqual(self.dump(), before)
        self.assertEqual(self.backups(), backups)
        self.instant -= timedelta(hours=1)
        self.department('合成乙')
        self.error(409, CONFIRM, dict(body, preview_token=token))
        self.assertEqual(self.office.read()['items'], [])

    def test_full_restore_expires_preview_even_when_revision_is_unchanged(self):
        original = self.request('/api/office', dict(action='save', revision=0,
                                                   item=self.row('unused', id='')))
        backup = self.request('/api/backup', {})['name']
        raw = self.request('/api/backup/download?name=' + backup)
        body = self.payload(self.row('new-after-restore'))
        before = self.request(PREVIEW, body)
        restored = self.request('/api/restore', dict(file=base64.b64encode(raw).decode('ascii')))
        self.assertTrue(restored['reload'])
        self.assertEqual(self.request('/api/office'), original)
        self.error(409, CONFIRM, dict(body, preview_token=before['preview_token']))
        after = self.request(PREVIEW, body)
        confirmed = self.confirm(body, after)
        self.assertEqual(len(confirmed['items']), 2)

    def test_confirm_inserts_new_rows_and_keeps_skipped_payload_bytes(self):
        original = self.row('PARENT', dept='旧科室原文')
        original_bytes = json.dumps(dict(original, stale_key='旧值'), ensure_ascii=False)
        with self.store.connect() as connection:
            connection.execute('CREATE TABLE office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            connection.execute('INSERT INTO office_items VALUES(?,?)', ('PARENT', original_bytes))
        body = self.payload(original, self.row('CHILD', parent='PARENT'))
        preview = self.request(PREVIEW, body)
        self.assertEqual(preview['report']['added'], 1)
        self.assertEqual(preview['report']['skipped'], 1)
        confirmed = self.confirm(body, preview)
        self.assertEqual([item['id'] for item in confirmed['items']], ['PARENT', 'CHILD'])
        self.assertEqual(confirmed['report']['imported_at'], '2026-11-30T23:30:00+08:00')
        self.assertFalse(confirmed['report']['attachments_included'])
        self.assertEqual(confirmed['report']['added'], 1)
        legacy = self.request('/api/office', dict(body, action='import', revision=confirmed['revision']))
        self.assertEqual(legacy, self.office.read())
        self.assertEqual(legacy['revision'], confirmed['revision'] + 1)
        self.assertEqual(self.office.read()['items'][1]['parent'], 'PARENT')
        with self.store.connect() as connection:
            self.assertEqual(connection.execute(
                "SELECT payload FROM office_items WHERE id='PARENT'"
            ).fetchone()[0], original_bytes)
            self.assertEqual(connection.execute(
                "SELECT value FROM meta WHERE key='office_schema_version'"
            ).fetchone()[0], '1')
            details = json.loads(connection.execute(
                'SELECT detail FROM audit ORDER BY seq DESC LIMIT 1'
            ).fetchone()[0])
        self.assertEqual(details['skipped'], 2)
        self.assertNotIn(original['title'], json.dumps(details, ensure_ascii=False))
        self.assertNotIn(original['dept'], json.dumps(details, ensure_ascii=False))

    def test_conflicts_and_invalid_parent_graph_report_rows_and_block_batch(self):
        started = self.request('/api/office', dict(action='import', **self.payload(self.row('X'))))
        body = self.payload(self.row('X', title='冲突'),
                            self.row('MISSING', parent='NOT-FOUND'),
                            self.row('SELF', parent='SELF'),
                            self.row('A', parent='B'), self.row('B', parent='A'),
                            self.row('VALID'))
        before = self.dump()
        backups = self.backups()
        result = self.request(PREVIEW, body)
        self.assertTrue(result['report']['blocked'])
        self.assertEqual(result['report']['conflicts'], 1)
        self.assertFalse(result.get('preview_token'))
        self.assertEqual({row['id'] for row in result['report']['rows'] if row.get('reason')},
                         {'X', 'MISSING', 'SELF', 'A', 'B'})
        self.error(409, CONFIRM, dict(body, preview_token='expired'))
        self.error(400, '/api/office', dict(body, action='import'))
        self.assertEqual(self.office.read(), started)
        self.assertEqual(self.dump(), before)
        self.assertEqual(self.backups(), backups)

    def test_collectible_receipts_are_preserved_during_explicit_target_remapping(self):
        target = self.department('收件科室')
        original_time = '2026-11-30T12:30:00'
        row = self.row('collection', kind='collections', targets=['OLD'],
                       received={'OLD': original_time})
        body = self.payload(row, mappings={'collection': {'targets': [target]}})
        preview = self.request(PREVIEW, body)
        self.assertTrue(preview['report']['blocked'])
        repaired = self.payload(row, mappings={
            'collection': {'targets': [target], 'target_ids': {'OLD': target}},
        })
        finished = self.confirm(repaired, self.request(PREVIEW, repaired))
        self.assertEqual(finished['items'][0]['targets'], [target])
        self.assertEqual(finished['items'][0]['received'], {target: original_time})

    def test_mid_insert_failure_keeps_old_payload_and_marker_state(self):
        self.request('/api/office', dict(action='save', revision=0,
                                        item=self.row('existing', id='')))
        with self.store.connect() as connection:
            connection.execute("""
                CREATE TRIGGER synthetic_failure BEFORE INSERT ON office_items
                WHEN new.id='will-fail' BEGIN
                    SELECT RAISE(ABORT,'synthetic migration failure');
                END
            """)
        body = self.payload(self.row('new-before-failure'), self.row('will-fail'))
        preview = self.request(PREVIEW, body)
        before = self.dump()
        backups = self.backups()
        self.error(400, CONFIRM, dict(body, preview_token=preview['preview_token']))
        self.assertEqual(self.dump(), before)
        self.assertEqual(len(self.backups() - backups), 1)

    def test_department_ambiguity_disabled_and_missing_collection_targets(self):
        unique = self.department('合成唯一')
        disabled = self.department('合成停用', '停用')
        ambiguous = self.department('合成同名')
        with self.store.connect() as connection:
            connection.execute('''
                INSERT INTO versions(entity,id,effective,payload,created,reason,batch)
                SELECT entity,?,effective,payload,created,reason,batch
                FROM versions WHERE id=?
            ''', ('SYNTHETIC-DUPLICATE', ambiguous))
        rows = [
            self.row('match', dept='合成唯一'),
            self.row('disabled', dept='合成停用'),
            self.row('ambiguous', dept='合成同名'),
            self.row('missing', kind='collections'),
            self.row('invalid-target', kind='collections', targets=[disabled]),
            self.row('bad-id', department='ABSENT'),
        ]
        result = self.request(PREVIEW, self.payload(*rows))
        self.assertTrue(result['report']['blocked'])
        self.assertEqual({row['id'] for row in result['report']['rows'] if row.get('reason')},
                         {'disabled', 'ambiguous', 'missing', 'invalid-target', 'bad-id'})
        self.assertEqual(result['items'][0]['department'], unique)
        body = self.payload(*rows, mappings={
            'disabled': {'department': unique}, 'ambiguous': {'department': ambiguous},
            'missing': {'targets': [unique]}, 'invalid-target': {'targets': [unique]},
            'bad-id': {'department': unique},
        })
        preview = self.request(PREVIEW, body)
        self.assertFalse(preview['report']['blocked'])
        result = self.confirm(body, preview)
        indexed = {row['id']: row for row in result['items']}
        self.assertEqual(indexed['missing']['targets'], [unique])
        self.assertEqual(indexed['invalid-target']['targets'], [unique])
        self.assertEqual(indexed['ambiguous']['department'], ambiguous)


if __name__ == '__main__':
    unittest.main()
