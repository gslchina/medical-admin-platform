import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from openpyxl import load_workbook
from medical_admin.db import Store, ValidationError
from medical_admin.excel import report

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from make_fixture_db import build


class BedStatistics(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store, self.ids = build(self.root / 'dated')

    def old_disabled_version(self, ward, at):
        # Only the synthetic legacy fixture may contain an invalid historical link.
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM versions WHERE entity='wards' AND id=?",
                               (self.ids[ward],)).fetchone()
            payload = dict(json.loads(row['payload']), status='停用')
            conn.execute('INSERT INTO versions(entity,id,effective,payload,created,reason,batch) VALUES(?,?,?,?,?,?,?)',
                         ('wards', row['id'], at, json.dumps(payload, ensure_ascii=False),
                          row['created'], 'synthetic legacy boundary', 'fixture-' + ward))

    def test_statistics_and_exports_at_each_boundary(self):
        self.old_disabled_version('quantity', '2026-11-17')
        self.old_disabled_version('detail', '2026-11-18')
        for day, total, a_count, floors in [('16', 12, 6, {'1','2'}), ('17', 3, 2, {'1'}), ('18', 0, 0, set())]:
            with self.subTest(day=day):
                view = self.store.view('2026-11-' + day)
                self.assertEqual((view['stats']['beds'], view['stats']['approved']), (total, 10))
                groups = view['bed_summary']
                self.assertEqual(sum(row['count'] for row in groups), total)
                a = next(d for d in view['data']['departments'] if d['id'] == self.ids['a'])
                self.assertEqual(a['bed_count'], a_count)
                self.assertEqual(set(a['inpatient_locations']), {'合成医疗楼 / ' + f for f in floors})
                book = load_workbook(io.BytesIO(report(view, 'beds')), read_only=True)
                try:
                    rows = list(book.active.values)[2:]
                    self.assertEqual(sum(r[4] for r in rows), total)
                    self.assertEqual({r[2] for r in rows}, floors)
                finally:
                    book.close()
                self.assertEqual(len(view['data']['beds']), 4)
                self.assertEqual(len(view['data']['allocations']), 6)

    def test_mode_switch_still_sees_legacy_source_groups(self):
        ward = self.store.current('2026-11-16')['wards'][self.ids['disabled']]
        with self.assertRaisesRegex(ValidationError, '数量台账与床位明细不一致'):
            self.store.apply([dict(entity='wards', id=ward['id'], effective='2026-11-16',
                                   data=dict(ward, status='启用', count_mode='床位明细'))])

    def test_zero_allocation_still_prevents_disabling(self):
        store = Store(self.root/'zero.sqlite3')
        at = '2026-11-16'
        ward = dict(name='合成病区', building='合成楼', floor='1', count_mode='数量台账', status='启用')
        identity, = store.apply([dict(entity='wards', effective=at, data=ward)])['ids']
        store.apply([dict(entity='allocations', effective=at,
                          data=dict(ward=identity, department='__mobile__', count=0))])
        with self.assertRaisesRegex(ValidationError, '已停用'):
            store.apply([dict(entity='wards', id=identity, effective=at, data=dict(ward, status='停用'))])
        self.assertEqual(store.view(at)['data']['allocations'][0]['count'], 0)
