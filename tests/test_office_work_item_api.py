"""Exercise the second-stage office API through a synthetic local server."""
import base64
import json
import unittest
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError

import test_http


OFFICE = '/api/office'
WORK_ITEMS = '/api/office/work-items'
MIGRATE = WORK_ITEMS + '/migrate'


class OfficeWorkItemApi(unittest.TestCase):
    request = test_http.HttpWorkflow.request
    tearDown = test_http.HttpWorkflow.tearDown

    def setUp(self):
        test_http.HttpWorkflow.setUp(self)
        self.instant = datetime(2026, 11, 30, 4, tzinfo=timezone.utc)
        self.store._clock = lambda: self.instant
        self.store._offset = lambda _: timedelta(hours=8)
        self.alpha = self.department('合成甲科')
        self.beta = self.department('合成乙科')
        self.disabled = self.department('合成停用', status='停用')

    def department(self, name, status='启用'):
        return self.store.apply([dict(
            entity='departments', effective='2026-01-01',
            data=dict(name=name, category='临床', status=status),
        )])['ids'][0]

    def change(self, action, **data):
        return self.request(OFFICE, dict(action=action, revision=self.request(OFFICE)['revision']) | data)

    def migrate(self):
        return self.request(MIGRATE, dict(revision=self.request(OFFICE)['revision']))

    def row(self, **fields):
        return dict(dict(title='合成立项', date='2026-11-30'), **fields)

    def legacy(self, **fields):
        item = dict(id='LEGACY', kind='collections', title='合成旧单科事项',
                    date='2026-11-30', status='待处理', priority='中',
                    targets=[self.alpha]) | fields
        return self.change('import', backup=dict(version=1, items=[item]))['items'][0]

    def error(self, expected, fn, *args, **kwargs):
        with self.assertRaises(HTTPError) as raised:
            fn(*args, **kwargs)
        with raised.exception as response:
            self.assertEqual(response.code, expected)

    def saved_row(self, result):
        return next(row for row in result['items'] if row['id'] == result['item_id'])

    def test_work_items_projects_ids_counts_and_legacy_view_from_one_revision(self):
        original = self.change('save', item=dict(kind='tasks', title='合成旧事项',
                               date='2026-12-03', status='待反馈', priority='中'))
        identifier = original['items'][0]['id']
        view = self.request(WORK_ITEMS)
        self.assertTrue(view['requires_migration'])
        self.assertEqual({key: view[key] for key in original}, original)
        self.assertEqual(view['kpis'], {
            'pending': {'count': 1, 'ids': [identifier]},
            'due_this_week': {'count': 1, 'ids': [identifier]},
            'overdue': {'count': 0, 'ids': []},
            'completed_this_month': {'count': 0, 'ids': []},
        })
        self.cookies.clear()
        self.error(401, self.request, WORK_ITEMS)

    def test_migration_required_then_new_task_writes_stable_ids_and_file_versions(self):
        before = self.request(OFFICE)
        self.error(409, self.change, 'work-save', item=self.row())
        self.assertEqual(self.request(OFFICE), before)
        self.migrate()
        self.assertFalse(self.request(WORK_ITEMS)['requires_migration'])
        minimal = self.saved_row(self.change('work-save', item=self.row()))
        described = self.saved_row(self.change('work-save', item=self.row(
            title='合成逾期事项', date='2026-11-29', owner='合成经办', dept='合成配合原文', priority='高',
        )))
        linked = self.saved_row(self.change('work-save', item=self.row(
            title='合成配合事项', department=self.alpha, content='合成背景',
        )))
        created = (minimal, described, linked)
        self.assertEqual(len({row['id'] for row in created}), 3)
        self.assertEqual([(row['kind'], row['owner'], row['dept'], row['priority']) for row in created], [
            ('tasks', '', '', '中'), ('tasks', '合成经办', '合成配合原文', '高'),
            ('tasks', '', '合成甲科', '中'),
        ])
        for row in created:
            self.assertEqual(row['status'], '待处理')
            self.assertNotIn('targets', row)
            self.assertNotIn('received', row)
        self.assertEqual(linked['content'], '合成背景')

        for version in (1, 2):
            self.change('upload', id=linked['id'], name='synthetic.txt', reported='2026-11-30',
                        note=f'合成版本 {version}',
                        file=base64.b64encode(f'bytes-version-{version}'.encode('ascii')).decode('ascii'))
        view = self.request(WORK_ITEMS)
        self.assertEqual(view['kpis']['pending']['ids'], [row['id'] for row in created])
        self.assertEqual(view['kpis']['overdue'], dict(count=1, ids=[described['id']]))
        self.assertEqual(len({file['id'] for file in view['files']}), 2)
        self.assertEqual({file['item'] for file in view['files']}, {linked['id']})
        self.assertEqual({self.request(OFFICE + '/file?id=' + file['id']) for file in view['files']},
                         {b'bytes-version-1', b'bytes-version-2'})
        with self.store.connect() as connection:
            self.assertEqual(dict(connection.execute('SELECT item,created_at FROM office_work_item_dates')),
                             {row['id']: '2026-11-30T12:00:00+08:00' for row in created})

    def test_new_validation_is_strict_while_legacy_single_target_and_raw_rows_stay_compatible(self):
        legacy = self.legacy()
        identifier = legacy['id']
        with self.store.connect() as connection:
            raw = json.dumps(dict(legacy, original='保留原始字节'), ensure_ascii=False, indent=2)
            connection.execute('UPDATE office_items SET payload=? WHERE id=?', (raw, identifier))
        self.migrate()
        before = self.request(OFFICE)
        for item in (
            self.row(title=''), self.row(date='2026-11-31'),
            self.row(owner='长'*81), self.row(department=self.disabled), self.row(priority='紧急'),
            self.row(targets=[self.alpha]), self.row(received={self.alpha:'2026-11-30T08:00:00'}),
            self.row(id=identifier), self.row(targets='not-a-list'),
        ):
            with self.subTest(item=item):
                self.error(400, self.change, 'work-save', item=item)
                self.assertEqual(self.request(OFFICE), before)
        self.change('work-save', item=self.row())
        with self.store.connect() as connection:
            self.assertEqual(connection.execute(
                'SELECT payload FROM office_items WHERE id=?', (identifier,)).fetchone()[0], raw)

    def test_historical_non_collection_receipts_stay_readable_when_saving(self):
        stamp = '2026-11-30T08:00:00+08:00'
        legacy = self.legacy(kind='tasks', status='待反馈', received={self.alpha:stamp})
        identifier = legacy['id']
        blocked = dict(id=identifier, department=self.alpha)
        before = self.request(OFFICE)
        for action in ('receive', 'receive-undo'):
            self.error(400, self.change, action, expected_received_at=stamp, **blocked)
        self.error(400, self.change, 'upload', name='synthetic.txt', **blocked,
                   file=base64.b64encode(b'no new per-department attachment').decode('ascii'))
        self.assertEqual(self.request(OFFICE), before)

        completed = self.change('save', item=dict(legacy,status='已完成',targets=[self.beta],received={}))
        self.assertEqual(completed['items'][0]['targets'], [self.alpha])
        self.assertEqual(completed['items'][0]['received'], {self.alpha:stamp})
        reopened = self.change('save', item=dict(completed['items'][0], status='待处理'))
        self.assertEqual(reopened['items'][0]['received'], {self.alpha:stamp})
        self.assertEqual(reopened['items'][0]['completed_at'], '')

    def test_attachment_cannot_mark_receipt_without_department(self):
        legacy = self.legacy()
        before = self.request(OFFICE)
        self.error(400, self.change, 'upload', id=legacy['id'], name='synthetic.txt',
                   received=True, file=base64.b64encode(b'no receipt').decode('ascii'))
        self.assertEqual(self.request(OFFICE), before)


if __name__ == '__main__':
    unittest.main()
