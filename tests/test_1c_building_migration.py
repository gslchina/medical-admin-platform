"""Verify the explicit building ID transition on synthetic SQLite stores."""
import io
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from openpyxl import load_workbook

from medical_admin import migrations
from medical_admin.db import ClosingConnection, Conflict, Store, ValidationError
from medical_admin.excel import preview, report, workbook
from medical_admin.server import Handler


START = '2026-01-01'
LATER = '2027-01-01'


class BuildingMigration(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.backups = self.folder / 'synthetic-backups'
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

    def summary(self, store=None):
        with (store or self.store).connect() as conn:
            return {
                'schema': conn.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0],
                'revision': self.store.revision(conn),
                'versions': [tuple(row) for row in conn.execute('SELECT * FROM versions ORDER BY seq')],
                'audit': [tuple(row) for row in conn.execute('SELECT * FROM audit ORDER BY seq')],
            }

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

    def test_explicit_migration_keeps_versions_and_restores_the_original_database(self):
        first = self.save('buildings', self.building('合成甲楼'))
        second = self.save('buildings', self.building('合成乙楼'), LATER)
        ward = self.save('wards', self.ward('合成病区', '合成甲楼'))
        self.save('wards', dict(self.ward('合成病区', '合成甲楼'), notes='同日后一个版本'), START, ward)
        self.save('wards', self.ward('后续病区', '合成乙楼'), LATER, ward)
        self.save('beds', dict(number='0001', ward=ward, department='__mobile__'))
        before = self.summary()
        old_versions = self.versions()
        maps = self.mappings({'合成甲楼': first, '合成乙楼': second})

        incomplete = self.store.preview_building_migration(maps[1:])
        self.assertFalse(incomplete['ready'])
        self.assertEqual(self.summary(), before)
        self.assertFalse(self.backups.exists())
        plan = self.store.preview_building_migration(maps)
        self.assertTrue(plan['ready'])
        self.assertEqual(plan['issues'], [])
        self.assertEqual({row['seq'] for row in plan['rows']}, {row['seq'] for row in maps})
        confirmed = self.store.migrate_buildings(maps, plan['confirmation'], folder=self.backups)
        self.assertTrue(confirmed['changed'])
        after = self.summary()
        self.assertEqual(after['schema'], '5')
        self.assertGreater(after['revision'], before['revision'])
        self.assertEqual(after['audit'][:-1], before['audit'])
        for row, previous, mapping in zip(self.versions(), old_versions, maps):
            payload = json.loads(row.pop('payload'))
            old = json.loads(previous.pop('payload'))
            self.assertEqual(row, previous)
            self.assertEqual(payload, dict(old, building=mapping['building_id']))
        self.assertEqual(self.store.current(START)['wards'][ward]['building_id'], first)
        self.assertEqual(self.store.current(LATER)['wards'][ward]['building_id'], second)
        self.assertEqual(self.store.view(LATER)['stats']['beds'], 1)

        repeat = self.store.migrate_buildings(maps, plan['confirmation'], folder=self.backups)
        self.assertFalse(repeat['changed'])
        self.assertEqual(self.summary(), after)
        saved = self.backups / confirmed['backup']
        self.assertEqual(list(self.backups.glob('*.sqlite3')), [saved])
        with sqlite3.connect(saved, factory=ClosingConnection) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0], '4')
            self.assertEqual(conn.execute("SELECT seq FROM sqlite_sequence WHERE name='audit'").fetchone()[0],
                             before['revision'])

        instance = SimpleNamespace(store=self.store, backups=self.backups, token='pre-restore-token')
        restored = Handler.restore_database(SimpleNamespace(server=instance), saved)
        self.assertTrue((self.backups / restored['before_restore']).is_file())
        self.assertNotEqual(instance.token, 'pre-restore-token')
        self.assertEqual(self.summary(), before)
        self.assertEqual(self.store.current(LATER)['wards'][ward]['building'], '合成乙楼')
        self.assertNotIn('building_id', self.store.current(LATER)['wards'][ward])

        Handler.restore_database(SimpleNamespace(server=instance), self.backups / restored['before_restore'])
        self.assertEqual(self.summary(), after)
        self.assertEqual(self.store.current(LATER)['wards'][ward]['building_id'], second)

    def test_preview_reports_ambiguity_stale_mapping_and_future_bed_collision(self):
        first = self.save('buildings', self.building('合成甲楼', '历史楼称'))
        second = self.save('buildings', self.building('合成乙楼', '另称；历史楼称'))
        ward_a = self.save('wards', self.ward('合成甲病区', '历史楼称'))
        ward_b = self.save('wards', self.ward('合成乙病区', '合成乙楼'))
        first_bed = self.save('beds', dict(number='0001', ward=ward_a, department='__mobile__'))
        second_bed = self.save('beds', dict(number='0001', ward=ward_b, department='__mobile__'), LATER)
        before = self.summary()

        ambiguous = self.store.preview_building_migration([])
        issue = next(item for item in ambiguous['issues'] if item['code'] == 'ambiguous_building')
        self.assertEqual(set(issue['candidate_ids']), {first, second})
        self.assertFalse(ambiguous['ready'])

        combined = self.mappings({'历史楼称': second, '合成乙楼': second})
        conflict = self.store.preview_building_migration(combined)
        issue = next(item for item in conflict['issues'] if item['code'] == 'duplicate_bed')
        self.assertEqual(issue['effective'], LATER)
        self.assertEqual(set(issue['bed_ids']), {first_bed, second_bed})
        with self.assertRaises(ValidationError):
            self.store.migrate_buildings(combined, conflict['confirmation'], folder=self.backups)
        self.assertEqual(self.summary(), before)

        separate = self.mappings({'历史楼称': first, '合成乙楼': second})
        allowed = self.store.preview_building_migration(separate)
        self.assertTrue(allowed['ready'])
        stale = [dict(separate[0], source_name='过期楼称'), separate[1]]
        self.assertFalse(self.store.preview_building_migration(stale)['ready'])
        self.store = self.reopen()
        with self.assertRaises(Conflict):
            self.store.migrate_buildings(separate, allowed['confirmation'], folder=self.backups)
        allowed = self.store.preview_building_migration(separate)
        self.save('buildings', self.building('无关合成楼'))
        with self.assertRaises(Conflict):
            self.store.migrate_buildings(separate, allowed['confirmation'], folder=self.backups)
        self.assertEqual(self.summary()['schema'], '4')
        self.assertFalse(self.backups.exists())

    def test_preview_rejects_unavailable_building_bad_floor_and_d5(self):
        available = self.save('buildings', self.building('合成启用楼', floors=3))
        disabled = self.save('buildings', self.building('合成停用楼', status='停用'))
        future = self.save('buildings', self.building('合成未来楼'), LATER)
        ward = self.save('wards', self.ward('合成病区', '旧称无对应楼', floor='4层'))
        expected = [(disabled, 'disabled_building'), (future, 'not_effective'), (available, 'invalid_floor')]
        for building, code in expected:
            with self.subTest(code=code):
                planned = self.store.preview_building_migration(self.mappings({'旧称无对应楼': building}))
                self.assertFalse(planned['ready'])
                issue = next(row for row in planned['issues'] if row['code'] == code)
                self.assertEqual((issue['ward_id'], issue['effective']), (ward, START))
                if code == 'not_effective':
                    self.assertEqual(issue['building_effective'], LATER)

        sufficient = self.save('buildings', self.building('合成替代楼'))
        self.save('wards', self.ward('合成病区', '旧称无对应楼'), START, ward)
        self.save('beds', dict(number='0002', ward=ward, department='__mobile__'))
        # Deliberately put a legacy D5 violation in the synthetic database.
        raw = self.versions()[-1]
        with self.store.connect() as conn:
            conn.execute('INSERT INTO versions(entity,id,effective,payload,created,reason,batch) VALUES(?,?,?,?,?,?,?)',
                         ('wards', ward, LATER, json.dumps(dict(json.loads(raw['payload']), status='停用')),
                          raw['created'], '合成旧异常', 'synthetic-d5'))
        before = self.summary()
        planned = self.store.preview_building_migration(self.mappings({'旧称无对应楼': sufficient}))
        self.assertFalse(planned['ready'])
        self.assertIn('d5', {row['code'] for row in planned['issues']})
        self.assertEqual(self.summary(), before)
        self.assertFalse(self.backups.exists())

    def test_cannot_confirm_an_unissued_preview(self):
        before = self.summary()
        with self.assertRaises(Conflict):
            self.store.migrate_buildings([], '0' * 64, folder=self.backups)
        self.assertEqual(self.summary(), before)
        self.assertFalse(self.backups.exists())

    def test_migration_failure_rolls_back_wards_version_marker_and_log(self):
        building = self.save('buildings', self.building('合成楼'))
        self.save('wards', self.ward('合成病区', '合成楼'))
        maps = self.mappings({'合成楼': building})
        plan = self.store.preview_building_migration(maps)
        before = self.summary()

        actual_log = migrations.log_migration

        def interrupted(connection, kind, version, when, details):
            actual_log(connection, kind, version, when, details)
            self.assertEqual(self.store.schema_version(connection), '5')
            raise OSError('synthetic interruption after migration log write')

        with patch.object(migrations, 'log_migration', interrupted), self.assertRaises(OSError):
            self.store.migrate_buildings(maps, plan['confirmation'], folder=self.backups)

        self.assertEqual(self.summary(), before)
        with self.store.connect() as connection:
            self.assertFalse(migrations.table_exists(connection, 'migration_log'))
        self.assertEqual(len(list(self.backups.glob('*.sqlite3'))), 1)
