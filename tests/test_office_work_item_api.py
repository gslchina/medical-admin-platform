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
        return dict(dict(title='合成立项', date='2026-11-30', internal=True, owner='合成经办'), **fields)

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
            'collection_in_progress': {'count': 0, 'ids': []},
            'completed_this_month': {'count': 0, 'ids': []},
        })
        self.cookies.clear()
        self.error(401, self.request, WORK_ITEMS)

    def test_migration_required_then_new_a_b_and_a_plus_b_write_stable_ids_and_file_versions(self):
        before = self.request(OFFICE)
        self.error(409, self.change, 'work-save', item=self.row())
        self.assertEqual(self.request(OFFICE), before)
        self.migrate()
        self.assertFalse(self.request(WORK_ITEMS)['requires_migration'])
        a = self.saved_row(self.change('work-save', item=self.row(dept='合成配合原文')))
        b = self.saved_row(self.change('work-save', item=self.row(
            internal=False, owner='旧隐藏字段', dept='旧隐藏字段', targets=[self.alpha, self.beta],
        )))
        both = self.saved_row(self.change('work-save', item=self.row(
            department=self.alpha, targets=[self.alpha, self.beta], content='合成背景',
        )))
        self.assertEqual(len({row['id'] for row in (a, b, both)}), 3)
        self.assertEqual([(row['kind'], row['owner'], row['dept']) for row in (a, b, both)], [
            ('tasks', '合成经办', '合成配合原文'), ('collections', '', ''),
            ('collections', '合成经办', '合成甲科'),
        ])
        self.assertEqual(both['status'], '待处理')
        self.assertEqual(both['content'], '合成背景')

        for version in (1, 2):
            self.change('upload', id=both['id'], name='synthetic.txt', reported='2026-11-30',
                        note=f'合成版本 {version}',
                        file=base64.b64encode(f'bytes-version-{version}'.encode('ascii')).decode('ascii'))
        view = self.request(WORK_ITEMS)
        self.assertEqual(view['kpis']['pending']['ids'], [a['id'], b['id'], both['id']])
        self.assertEqual(view['kpis']['collection_in_progress']['ids'], [b['id'], both['id']])
        self.assertEqual(len({file['id'] for file in view['files']}), 2)
        self.assertEqual({file['item'] for file in view['files']}, {both['id']})
        self.assertEqual({self.request(OFFICE + '/file?id=' + file['id']) for file in view['files']},
                         {b'bytes-version-1', b'bytes-version-2'})
        with self.store.connect() as connection:
            self.assertEqual(dict(connection.execute('SELECT item,created_at FROM office_work_item_dates')),
                             {row['id']: '2026-11-30T12:00:00+08:00' for row in (a, b, both)})

    def test_new_validation_is_strict_while_legacy_single_target_and_raw_rows_stay_compatible(self):
        r = self.change('save', item=dict(kind='collections', title='合成旧单科事项',
                        date='2026-11-30', status='待处理', priority='中', targets=[self.alpha]))
        identifier = r['items'][0]['id']
        with self.store.connect() as connection:
            raw = json.dumps(dict(r['items'][0], original='保留原始字节'), ensure_ascii=False, indent=2)
            connection.execute('UPDATE office_items SET payload=? WHERE id=?', (raw, identifier))
        self.migrate()
        before = self.request(OFFICE)
        for item in (
            self.row(title=''), self.row(date='2026-11-31'), self.row(internal='true'),
            self.row(owner='  '), self.row(department=self.disabled),
            self.row(internal=False, targets=[]), self.row(targets=[self.alpha]),
            self.row(targets=[self.alpha, self.alpha]), self.row(targets=[self.alpha, self.disabled]),
            self.row(id=identifier), self.row(targets='not-a-list'),
        ):
            with self.subTest(item=item):
                self.error(400, self.change, 'work-save', item=item)
                self.assertEqual(self.request(OFFICE), before)
        self.change('work-save', item=self.row())
        with self.store.connect() as connection:
            self.assertEqual(connection.execute(
                'SELECT payload FROM office_items WHERE id=?', (identifier,)).fetchone()[0], raw)

    def test_historical_non_collection_receipts_follow_targets_without_changing_attachment_scope(self):
        legacy = self.change('save', item=dict(kind='tasks', title='合成旧督办名册',
                             date='2026-11-30', status='待反馈', priority='中',
                             targets=[self.alpha]))['items'][0]
        identifier = legacy['id']
        self.assertEqual(self.request(WORK_ITEMS)['kpis']['collection_in_progress']['ids'], [identifier])
        targeted = dict(id=identifier, department=self.alpha)
        checked = self.change('receive', expected_received_at=None, **targeted)
        stamp = checked['items'][0]['received'][self.alpha]
        self.error(400, self.change, 'receive', id=identifier, department=self.beta,
                   expected_received_at=None)
        self.error(400, self.change, 'upload', name='synthetic.txt', **targeted,
                   file=base64.b64encode(b'no per-department attachment for this type').decode('ascii'))
        self.assertEqual(self.request(OFFICE), checked)
        self.instant += timedelta(minutes=2)
        self.change('receive', expected_received_at=stamp, **targeted)
        undone = self.change('receive-undo', expected_received_at=None, **targeted)
        self.assertEqual(undone['items'][0]['received'], {self.alpha: stamp})
        self.assertEqual(undone['items'][0]['kind'], 'tasks')
        completed = self.change('save', item=dict(undone['items'][0], status='已完成'))
        self.error(400, self.change, 'receive', expected_received_at=stamp, **targeted)
        self.assertEqual(self.request(OFFICE), completed)

    def test_receipt_undo_restores_prior_exact_timestamp_only_for_the_latest_matching_operation(self):
        item = self.change('save', item=dict(kind='collections', title='合成收件事项',
                           date='2026-11-30', status='待处理', priority='中', targets=[self.alpha]))['items'][0]
        fields = dict(id=item['id'], department=self.alpha)
        first = self.change('receive', expected_received_at=None, **fields)
        first_stamp = first['items'][0]['received'][self.alpha]
        self.instant += timedelta(minutes=3)
        removed = self.change('receive', expected_received_at=first_stamp, **fields)
        self.assertEqual(removed['items'][0]['received'], {})
        self.error(409, self.change, 'receive-undo', expected_received_at=first_stamp, **fields)
        self.assertEqual(self.request(OFFICE), removed)
        undid = self.change('receive-undo', expected_received_at=None, **fields)
        self.assertEqual(undid['items'][0]['received'][self.alpha], first_stamp)
        self.error(409, self.change, 'receive-undo', expected_received_at=first_stamp, **fields)
        self.assertEqual(self.request(OFFICE), undid)

        latest = self.change('receive', expected_received_at=first_stamp, **fields)
        note = self.change('note', id=item['id'], text='另一笔推进备注')
        self.error(409, self.change, 'receive-undo', expected_received_at=None,
                   revision=latest['revision'], **fields)
        self.error(409, self.change, 'receive-undo', expected_received_at=None, **fields)
        self.assertEqual(self.request(OFFICE), note)

        added = self.change('receive', expected_received_at=None, **fields)
        reversed_add = self.change('receive-undo', expected_received_at=added['items'][0]['received'][self.alpha],
                                   **fields)
        self.assertEqual(reversed_add['items'][0]['received'], {})


if __name__ == '__main__':
    unittest.main()
