"""Exercise the closed-loop office data contract on a synthetic HTTP server."""
import base64
import json
from datetime import datetime, timedelta, timezone
import unittest
from urllib.error import HTTPError

import test_http


MIGRATE = '/api/office/work-items/migrate'
SUMMARY = '/api/office/work-items/summary?start=2026-12-01&end=2026-12-31'


class OfficeWorkflowHttp(unittest.TestCase):
    request = test_http.HttpWorkflow.request
    tearDown = test_http.HttpWorkflow.tearDown

    def setUp(self):
        test_http.HttpWorkflow.setUp(self)
        self.instant = datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)
        self.store._clock = lambda: self.instant
        self.store._offset = lambda _: timedelta(hours=8)

    def save(self, title, **fields):
        item = dict(kind='tasks', title=title, date='2026-12-01', status='进行中', priority='中')
        result = self.request('/api/office', dict(action='save', item=item | fields,
                              revision=self.request('/api/office')['revision']))
        return next(row for row in result['items'] if row['title'] == title)

    def revision(self):
        return self.request('/api/office')['revision']

    def assert_http_error(self, status, path, body=None, **kwargs):
        with self.assertRaises(HTTPError) as caught:
            self.request(path, body, **kwargs)
        with caught.exception as response:
            self.assertEqual(response.code, status)

    def test_legacy_records_stay_readable_and_migration_obeys_write_guards(self):
        old = self.save('合成历史事项')
        before = self.request('/api/office')
        revision = before['revision']
        self.assert_http_error(403, MIGRATE, dict(revision=revision), token=False)
        self.assert_http_error(400, MIGRATE, dict(revision=True))
        self.assert_http_error(409, MIGRATE, dict(revision=revision - 1))
        preview = self.request(MIGRATE, dict(revision=revision, preview=True))
        self.assertTrue(preview['requires_migration'])
        self.assertEqual(self.request('/api/office'), before)
        self.assertEqual(self.request(SUMMARY)['missing_creation_count'], 1)
        self.request(MIGRATE, dict(revision=revision))
        self.assertEqual(self.request('/api/office')['items'], before['items'])
        result = self.request(SUMMARY)
        self.assertEqual(result['indicators']['started'], dict(count=0, ids=[]))
        self.assertEqual(result['kpis']['pending']['ids'], [old['id']])
        self.assertEqual(result['missing_creation_count'], 1)
        self.assert_http_error(400, '/api/office/work-items/summary?start=2026-12-31&end=2026-12-01')
        self.cookies.clear()
        self.assert_http_error(401, SUMMARY)

    def test_migrated_backup_restores_archived_payload_and_attachments_exactly(self):
        item = self.save('合成已归档事项', status='已完成', dept='原配合部门')
        identifier = item['id']
        self.request('/api/office', dict(action='note', id=identifier, text='合成原备注',
                     revision=self.revision()))
        for version in (1, 2):
            self.request('/api/office', dict(action='upload', id=identifier, name='synthetic.txt',
                         file=base64.b64encode(f'content-v{version}'.encode('ascii')).decode('ascii'),
                         reported='2026-12-01', note=f'合成版本 {version}', revision=self.revision()))
        with self.store.connect() as connection:
            item = json.loads(connection.execute('SELECT payload FROM office_items').fetchone()[0])
            item['dept'] += '  '
            original = json.dumps(item, ensure_ascii=False, indent=2)
            connection.execute('UPDATE office_items SET payload=? WHERE id=?', (original, identifier))
            files = [tuple(row) for row in connection.execute('SELECT * FROM office_files ORDER BY id')]
        self.request(MIGRATE, dict(revision=self.revision()))
        name = self.request('/api/backup', {})['name']
        archived = self.request('/api/backup/download?name=' + name)
        self.save('合成另一个事项')
        self.request('/api/restore', dict(file=base64.b64encode(archived).decode('ascii')))
        with self.store.connect() as connection:
            self.assertEqual([tuple(row) for row in connection.execute('SELECT id,payload FROM office_items')],
                             [(identifier, original)])
            self.assertEqual([tuple(row) for row in connection.execute('SELECT * FROM office_files ORDER BY id')],
                             files)

    def test_created_date_survives_edits_notes_and_backup_restore(self):
        self.request(MIGRATE, dict(revision=self.revision()))
        departments = [self.store.apply([dict(entity='departments', effective='2026-01-01',
                        data=dict(name=name, status='启用', category='临床'))])['ids'][0]
                       for name in ['合成甲科', '合成乙科']]
        item = self.save('合成组合事项', kind='collections', owner='合成经办',
                         department=departments[0], targets=departments, content='合成背景')
        identifier = item['id']
        self.instant += timedelta(days=1)
        self.request('/api/office', dict(action='note', id=identifier, text='合成推进备注',
                     revision=self.revision()))
        self.save(**dict(item, status='已完成'))
        result = self.request(SUMMARY)
        self.assertEqual(result['indicators']['started']['ids'], [identifier])
        self.assertEqual(result['indicators']['completed']['ids'], [identifier])
        self.assertEqual(result['indicators']['on_time_rate']['rate'], 0)
        self.assertEqual(result['items'][0]['notes'][0]['text'], '合成推进备注')
        self.assertEqual(result['items'][0]['created_at'], '2026-12-01T07:30:00+08:00')
        limited = self.request('/api/office/work-items/summary?start=2026-12-02&end=2026-12-31')
        self.assertEqual(limited['indicators']['started']['ids'], [])
        self.assertEqual(limited['indicators']['completed']['ids'], [identifier])
        self.assertEqual(self.request(SUMMARY + '&owner=another')['items'], [])

        name = self.request('/api/backup', {})['name']
        saved = self.request('/api/backup/download?name=' + name)
        self.request('/api/office', dict(action='delete', id=identifier, revision=self.revision()))
        self.assertEqual(self.request(SUMMARY)['indicators']['started']['count'], 0)
        self.request('/api/restore', dict(file=base64.b64encode(saved).decode('ascii')))
        self.assertEqual(self.request(SUMMARY)['items'], result['items'])
        self.assertNotIn('created_at', self.request('/api/office')['items'][0])
