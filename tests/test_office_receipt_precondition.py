"""Check that retired receipt actions are read-only on a temporary office ledger."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from medical_admin.db import Store, ValidationError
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
        self.stamp = '2026-11-26T08:00:00+08:00'
        self.identifier = 'LEGACY'
        item = dict(id=self.identifier, kind='collections', title='合成收件事项',
                    date='2026-11-26', status='进行中', priority='中',
                    targets=[self.department], received={self.department:self.stamp})
        self.office.change(dict(action='import', revision=seeded['revision'],
                                backup=dict(version=1, items=[item])))

    def test_disabled_actions_leave_receipts_and_revision_unchanged(self):
        before = self.office.read()
        for action in ('receive', 'receive-undo'):
            for revision in (before['revision'], before['revision'] - 1):
                with self.subTest(action=action, revision=revision):
                    with self.assertRaisesRegex(ValidationError, '科室收件已停用'):
                        self.office.change(dict(action=action, id=self.identifier,
                                               department=self.department, revision=revision))
                    self.assertEqual(self.office.read(), before)

    def test_historical_audit_reader_still_returns_the_original_receipt(self):
        metadata = dict(action='receive', receipt=dict(item=self.identifier,
                        department=self.department, before=self.stamp, after=None))
        with self.store.connect() as connection:
            revision = connection.execute(
                'INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                (self.stamp, '日常办公', json.dumps(metadata))).lastrowid
            self.assertEqual(self.office.receipt_before(connection, revision,
                                                        self.identifier,self.department,None), self.stamp)


if __name__ == '__main__':
    unittest.main()
