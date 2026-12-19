import unittest

from medical_admin.db import Store
from medical_admin.schema import MOBILE


class ScannedRows(dict):
    def __init__(self, rows):
        super().__init__(enumerate(rows))
        self.scans = 0

    def values(self):
        self.scans += 1
        return super().values()


class WorkbenchAggregation(unittest.TestCase):
    def test_enabled_bed_summary_groups_mixed_modes_in_one_pass(self):
        beds = ScannedRows([
            dict(ward='detail', department='a'),
            dict(ward='count', department='a'),
            dict(ward='closed', department='b'),
            dict(ward='detail', department=MOBILE),
        ])
        allocations = ScannedRows([
            dict(ward='detail', department='a', count=3),
            dict(ward='count', department='b', count=12),
            dict(ward='closed', department='b', count=20),
            dict(ward='count', department=MOBILE, count=2),
        ])
        state = {
            'wards': {
                'detail': dict(id='detail', status='启用', count_mode='床位明细'),
                'count': dict(id='count', status='启用', count_mode='数量台账'),
                'closed': dict(id='closed', status='停用', count_mode='床位明细'),
            },
            'departments': {'a': dict(id='a'), 'b': dict(id='b')},
            'beds': beds,
            'allocations': allocations,
        }
        summary = Store.bed_summary(None, state, enabled_only=True)
        self.assertEqual(summary, [
            dict(ward='detail', department='a', count=1, detail=1, quantity=3, mode='床位明细'),
            dict(ward='detail', department=MOBILE, count=1, detail=1, quantity=0, mode='床位明细'),
            dict(ward='count', department='a', count=0, detail=1, quantity=0, mode='数量台账'),
            dict(ward='count', department='b', count=12, detail=0, quantity=12, mode='数量台账'),
            dict(ward='count', department=MOBILE, count=2, detail=0, quantity=2, mode='数量台账'),
        ])
        self.assertEqual((beds.scans, allocations.scans), (1, 1), '各类源记录应只遍历一次')
