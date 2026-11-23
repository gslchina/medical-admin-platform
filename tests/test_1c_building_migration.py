"""Verify the explicit building ID transition on synthetic SQLite stores."""
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from openpyxl import load_workbook

from medical_admin.db import Store, ValidationError
from medical_admin.excel import preview, report, workbook


START = '2026-01-01'
LATER = '2027-01-01'


class BuildingMigration(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clock = lambda: datetime(2026, 11, 23, 5, tzinfo=timezone.utc)
        self.offset = lambda instant: timedelta(hours=8)
        self.store = self.reopen()

    def reopen(self):
        return Store(self.folder / 'building-test.sqlite3', clock=self.clock, offset=self.offset)

    @staticmethod
    def building(name, aliases='', status='启用', floors=5):
        return dict(name=name, aliases=aliases, floors=floors, status=status)

    @staticmethod
    def ward(name, building, floor='2层', mode='床位明细'):
        return dict(name=name, building=building, floor=floor, count_mode=mode, status='启用')

    def save(self, entity, data, effective=START, record_id=None):
        return self.store.apply([dict(entity=entity, id=record_id, data=data,
                                      effective=effective)])['ids'][0]

    def versions(self, entity='wards'):
        with self.store.connect() as conn:
            return [dict(row) for row in conn.execute(
                'SELECT * FROM versions WHERE entity=? ORDER BY seq', (entity,))]

    def mappings(self, building_by_source):
        return [dict(ward_id=row['id'], seq=row['seq'], effective=row['effective'],
                     source_name=source, building_id=building_by_source[source])
                for row in self.versions() if (source := json.loads(row['payload'])['building']) in building_by_source]

    def seed_raw_v5(self, building_by_source):
        mappings = self.mappings(building_by_source)
        with self.store.connect() as conn:
            for mapping in mappings:
                raw = conn.execute('SELECT payload FROM versions WHERE seq=?', (mapping['seq'],)).fetchone()[0]
                payload = dict(json.loads(raw), building=mapping['building_id'])
                conn.execute('UPDATE versions SET payload=? WHERE seq=?',
                             (json.dumps(payload, ensure_ascii=False), mapping['seq']))
            conn.execute("UPDATE meta SET value='5' WHERE key='schema'")
        self.store = self.reopen()

    def test_v5_store_keeps_display_names_and_accepts_legacy_form_writes(self):
        building = self.save('buildings', self.building('合成甲楼'))
        ward = self.save('wards', self.ward('合成病区', '合成甲楼'))
        self.seed_raw_v5({'合成甲楼': building})

        current = self.store.current(START)['wards'][ward]
        self.assertEqual((current['building'], current['building_id']), ('合成甲楼', building))
        self.assertEqual(self.store.view(START)['data']['wards'], [current])

        history = self.store.history('wards', ward)[0]['payload']
        self.assertEqual((history['building'], history['building_id']), ('合成甲楼', building))
        self.save('wards', dict(history, notes='合成纠错'), LATER, ward)
        self.assertEqual(json.loads(self.versions()[-1]['payload'])['building'], building)

        with self.assertRaises(ValidationError):
            self.save('wards', self.ward('找不到的楼', '无对应合成楼'))
        with self.assertRaises(ValidationError):
            self.save('wards', self.ward('名称字段误写 ID', building))
        with self.assertRaises(ValidationError):
            self.save('wards', dict(history, building_id='不存在'), LATER, ward)
        for update in (self.building('改名'), self.building('合成甲楼', status='停用'),
                       self.building('合成甲楼', floors=1)):
            with self.subTest(update=update), self.assertRaises(ValidationError):
                self.save('buildings', update, LATER, building)

        # The caller can submit a ward before the building that makes it valid.
        new_ward, new_building = self.store.apply([
            dict(entity='wards', effective=LATER, data=self.ward('同批病区', '同批楼')),
            dict(entity='buildings', effective=LATER, data=self.building('同批楼')),
        ])['ids']
        self.assertEqual(self.store.current(LATER)['wards'][new_ward]['building_id'], new_building)
        only_id = self.ward('直接 ID 病区', '')
        only_id['building_id'] = new_building
        saved_by_id = self.save('wards', only_id, LATER)
        self.assertEqual(self.store.current(LATER)['wards'][saved_by_id]['building'], '同批楼')

    def test_v5_excel_round_trip_retains_names_and_leading_zeroes(self):
        buildings = {name: self.save('buildings', self.building(name)) for name in ('合成甲楼', '合成乙楼')}
        wards = {name: self.save('wards', self.ward(f'{name}病区', name)) for name in buildings}
        self.save('wards', self.ward('合成台账病区', '合成甲楼', mode='数量台账'))
        self.seed_raw_v5(buildings)
        for ward in wards.values():
            self.save('beds', dict(number='0012', ward=ward, department='__mobile__'))
        with self.assertRaises(ValidationError):
            self.save('beds', dict(number='0012', ward=wards['合成甲楼'], department='__mobile__'))

        view = self.store.view(START)
        for entity, column, expected in [('wards', 'C', '合成甲楼'), ('beds', 'A', '0012')]:
            book = workbook(entity, view['data'][entity], view['data'], START)
            ws = load_workbook(io.BytesIO(book))
            try:
                self.assertEqual(ws.active[f'{column}2'].value, expected)
                self.assertEqual(ws.active[f'{column}2'].data_type, 's')
            finally:
                ws.close()
            result = preview(self.store, entity, book, START)
            self.assertEqual(result['errors'], [])
            self.assertEqual(result['changes'], [])

        sheet = load_workbook(io.BytesIO(report(view, 'beds')))
        try:
            self.assertEqual({sheet.active['B3'].value, sheet.active['B4'].value}, set(buildings))
        finally:
            sheet.close()
        self.assertEqual(view['stats']['beds'], 2)
