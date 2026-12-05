"""Synthetic report cases for the unified office work ledger."""
from datetime import date, timedelta, timezone
import json
import unittest

from medical_admin.metrics import office_work_item_metrics


LOCAL_ZONE = timezone(timedelta(hours=8))


def item(identifier, **fields):
    return {'id': identifier, 'status': '待处理', **fields}


class OfficeWorkItemMetrics(unittest.TestCase):
    def report(self, rows, creation_dates=None, *, owner=None,
               start=date(2026, 12, 1), end=date(2026, 12, 31), today=date(2027, 1, 1)):
        return office_work_item_metrics(
            rows, creation_dates or {}, owner=owner, start=start, end=end, today=today,
            local_time=lambda instant: instant.astimezone(LOCAL_ZONE),
        )

    def test_kpis_share_deduplicated_ids_across_the_local_week_and_month(self):
        monday = item('week-left', date='2026-12-28', targets=['dept-a'])
        rows = [
            monday,
            item('last-sunday', date='2026-12-27'),
            item('week-right', date='2027-01-03'),
            item('next-monday', date='2027-01-04'),
            monday.copy(),
            item('local-january', status='已完成', date='2027-01-02', targets=['dept-a'],
                 completed_at='2026-12-31T16:01:00+00:00'),
            item('wall-december', status='已完成', completed_at='2026-12-31T23:55:00'),
            item('unknown-completion', status='已完成'),
        ]

        self.assertEqual(self.report(rows)['kpis'], {
            'pending': {'count': 4, 'ids': ['week-left', 'last-sunday', 'week-right', 'next-monday']},
            'due_this_week': {'count': 2, 'ids': ['week-left', 'week-right']},
            'overdue': {'count': 2, 'ids': ['week-left', 'last-sunday']},
            'completed_this_month': {'count': 1, 'ids': ['local-january']},
        })

    def test_period_creation_and_completion_use_their_own_dates(self):
        rows = [
            item('late', status='已完成', date='2026-12-10',
                 completed_at='2026-12-10T19:00:00+00:00'),
            item('same-day', status='已完成', date='2026-12-31',
                 completed_at='2026-12-31T23:59:59'),
            item('early', status='已完成', date='2026-12-03',
                 completed_at='2026-11-30T16:00:00+00:00'),
            item('bad-due', status='已完成', date='invalid', completed_at='2026-12-12T13:00:00'),
            item('reopened', date='2026-12-10', completed_at='2026-12-07T12:00:00'),
            item('old-without-completion', status='已完成', date='2026-12-09'),
            item('outside-period', status='已完成', date='2026-12-31',
                 completed_at='2026-12-31T16:01:00+00:00'),
        ]
        result = self.report(rows, {
            'late': '2026-11-30T16:00:00+00:00',
            'same-day': '2026-12-31T23:59:59',
            'early': '2026-11-30T23:50:00',
            'bad-due': 'invalid',
            'outside-period': '2026-12-31T17:00:00+00:00',
        })

        self.assertEqual(result['indicators']['started'], {'count': 2, 'ids': ['late', 'same-day']})
        self.assertEqual(result['indicators']['completed'],
                         {'count': 4, 'ids': ['late', 'same-day', 'early', 'bad-due']})
        self.assertEqual(result['indicators']['on_time_rate'], {
            'rate': 2 / 3, 'eligible_ids': ['late', 'same-day', 'early'],
            'on_time_ids': ['same-day', 'early'],
        })
        self.assertEqual(result['missing_creation_count'], 3)
        self.assertEqual(result['detail_ids'], ['bad-due', 'early', 'late', 'same-day'])
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_response_rate_uses_unique_targets_and_equal_weight(self):
        first = item('two', date='2026-12-01', owner='合成经办', targets=['a', 'a', 'b'],
                     received={'a': '2026-11-30T22:00:00', 'b': 'invalid',
                               'unlisted': '2026-12-09T00:00:00'})
        rows = [
            first, first.copy(),
            item('four', status='已完成', date='2026-12-31', targets=['a', 'b', 'c', 'd'],
                 received={'a': '2026-12-31T23:59:59', 'b': '2026-12-31T15:59:59+00:00',
                           'c': '2026-12-01T10:00:00', 'd': '2026-12-15T12:00:00'}),
            item('one', date='2026-12-05', targets=['a', 'a']),
            item('out', date='2027-01-01', targets=['a', 'b']),
            item('malformed-targets', date='2026-12-31', targets='not a list'),
        ]

        result = self.report(rows)
        self.assertEqual(result['indicators']['response_rate'], {
            'rate': 0.75,
            'collections': [{'id': 'two', 'received': 1, 'expected': 2},
                            {'id': 'four', 'received': 4, 'expected': 4}],
        })
        self.assertEqual(result['detail_ids'], ['four', 'two'])

    def test_period_end_includes_local_day_and_rejects_later_receipts(self):
        rows = [item('single-day', date='2027-01-01', targets=['a', 'b', 'c'],
                     received={'a': '2026-12-31T16:00:00+00:00',
                               'b': '2027-01-01T23:59:59',
                               'c': '2027-01-01T16:00:00+00:00'})]

        same_day = date(2027, 1, 1)
        result = self.report(rows, start=same_day, end=same_day)
        self.assertEqual(result['indicators']['response_rate'], {
            'rate': 2 / 3, 'collections': [{'id': 'single-day', 'received': 2, 'expected': 3}],
        })

    def test_exact_owner_filter_and_empty_denominators(self):
        rows = [
            item('owner', owner='甲', date='2026-12-10'),
            item('prefix', owner='甲乙', date='2026-12-20'),
            item('unassigned', owner='', date='2026-12-10'),
            item('old-unassigned', date='2026-12-10'),
        ]
        created = {'owner': '2026-12-01T12:00:00', 'prefix': '2026-12-01T12:00:00',
                   'unassigned': '2026-12-10T12:00:00', 'not-a-row': '2026-12-10T12:00:00'}
        self.assertEqual(self.report(rows, created, owner='甲')['indicators']['started'],
                         {'count': 1, 'ids': ['owner']})

        result = self.report(rows, created, owner='')
        self.assertEqual(result['kpis']['pending'],
                         {'count': 2, 'ids': ['unassigned', 'old-unassigned']})
        self.assertEqual(result['indicators']['started'], {'count': 1, 'ids': ['unassigned']})
        self.assertEqual(result['missing_creation_count'], 1)
        self.assertEqual(result['indicators']['response_rate'], {'rate': None, 'collections': []})
        self.assertEqual(result['indicators']['on_time_rate'],
                         {'rate': None, 'eligible_ids': [], 'on_time_ids': []})

    def test_reversed_range_raises_before_aggregation(self):
        with self.assertRaises(ValueError):
            self.report([], start=date(2027, 1, 1), end=date(2026, 12, 31))
