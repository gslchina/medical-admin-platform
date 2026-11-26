"""Exercise optimistic receipt state checks on a temporary office ledger."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from medical_admin.db import Conflict, Store, ValidationError
from medical_admin.office import Office


class ReceiptPrecondition(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = datetime(2026, 11, 26, tzinfo=timezone.utc)
        self.store = Store(folder / 'synthetic-receipt.sqlite3', clock=lambda: self.now,
                           offset=lambda instant: timedelta(hours=8))
        self.office = Office(self.store)
        seeded = self.store.apply([dict(
            entity='departments', effective='2026-01-01',
            data=dict(name='合成应报科室', category='临床', status='启用'),
        )])
        self.department = seeded['ids'][0]
        state = self.office.change(dict(action='save', revision=seeded['revision'], item=dict(
            kind='collections', title='合成收件事项', date='2026-11-26', status='进行中',
            priority='中', targets=[self.department],
        )))
        self.identifier = state['items'][0]['id']

    def toggle(self, **precondition):
        request = dict(action='receive', id=self.identifier, department=self.department,
                       revision=self.office.read()['revision'])
        return self.office.change(request | precondition)

    def received_at(self, response):
        return response['items'][0]['received'].get(self.department)

    def test_stale_receipt_state_conflicts_at_current_revision(self):
        first = self.toggle(expected_received_at=None)
        first_stamp = self.received_at(first)
        self.assertEqual(first_stamp, '2026-11-26T08:00:00+08:00')
        with self.assertRaises(Conflict):
            self.toggle(expected_received_at=None)
        self.assertEqual(self.office.read(), first)

        self.assertIsNone(self.received_at(self.toggle(expected_received_at=first_stamp)))
        self.now += timedelta(seconds=1)
        latest = self.toggle(expected_received_at=None)
        self.assertNotEqual(self.received_at(latest), first_stamp)
        with self.assertRaises(Conflict):
            self.toggle(expected_received_at=first_stamp)
        self.assertEqual(self.office.read(), latest)

    def test_invalid_state_types_leave_receipt_and_revision_unchanged(self):
        before = self.office.read()
        for invalid in (True, 1, [], {}):
            with self.subTest(value=invalid):
                with self.assertRaises(ValidationError) as raised:
                    self.toggle(expected_received_at=invalid)
                self.assertNotIsInstance(raised.exception, Conflict)
                self.assertEqual(self.office.read(), before)

    def test_field_omission_keeps_legacy_toggle_and_revision_behavior(self):
        before = self.office.read()
        first = self.toggle()
        self.assertIsNotNone(self.received_at(first))
        with self.assertRaises(Conflict):
            self.toggle(expected_received_at=self.received_at(first), revision=before['revision'])
        self.assertEqual(self.office.read(), first)
        second = self.toggle()
        self.assertIsNone(self.received_at(second))
        self.assertEqual(second['revision'], before['revision'] + 2)


if __name__ == '__main__':
    unittest.main()
