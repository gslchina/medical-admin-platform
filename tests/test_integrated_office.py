"""Office references select existing records, with no inferred link or completion."""
import tempfile
import unittest
from pathlib import Path

from medical_admin.db import Store, ValidationError, Conflict
from medical_admin.migrations import migrate_office_workflow
from medical_admin.office import Office, Training


class OfficeLinks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'synthetic.sqlite3')
        self.office = Office(self.store)
        migrate_office_workflow(self.store, self.office.read()['revision'])

    def change(self, action, **kw):
        return self.office.change(dict(action=action, revision=self.office.read()['revision'], **kw))

    def test_create_edit_legacy_client_conflict_and_unlink(self):
        ref = dict(kind='consultations', key='2026-10')
        self.change('work-save', item=dict(title='不是按标题猜测', related=ref))
        row, = self.office.work_items()['items']
        self.assertEqual(ref, row.pop('related'))
        old = self.office.read()['revision']
        self.change('save', item=dict(row, title='改期', date='2027-02-05'))
        self.assertEqual(self.office.read()['items'][0]['related'], ref)
        with self.assertRaises(Conflict):
            self.office.change(dict(action='save', revision=old, item=dict(row, related=None)))
        self.change('save', item=dict(row, related=None))
        self.assertNotIn('related', self.office.read()['items'][0])

    def test_invalid_references_roll_back(self):
        before = self.office.read()
        for ref in ('', {}, {'kind':'ward','key':'missing'}, {'kind':'training','key':'missing'},
                    {'kind':'task','key':'1'}, {'kind':'consultations','key':'2026-13'},
                    {'kind':'consultations','key':'2026-10','name':'多余'},
                    {'kind':'consultations','key':'2026-1'}):
            with self.subTest(ref=ref), self.assertRaises(ValidationError):
                self.change('work-save', item=dict(title='核对',related=ref))
            self.assertEqual(self.office.read(), before)
        with self.assertRaises(ValidationError):
            self.change('memo-save', item=dict(title='核对',related=dict(kind='consultations',key='2026-01')))
        self.assertEqual(self.office.read(), before)

    def test_link_by_identifier_and_pending_metric(self):
        today = self.store.local_now().date().isoformat()
        dept, ward = self.store.apply([
            dict(entity='departments', effective=today, data=dict(name='合成科', category='临床',status='启用')),
            dict(entity='wards', effective=today, data=dict(name='合成病区', building='1号楼',
                 floor='3层',status='启用',count_mode='床位明细'))])['ids']
        service = Training(self.store)
        task = service.change(dict(revision=service.read()['revision'], action='task',
                                   entry=dict(department=dept, title='合成任务')))['id']
        self.assertEqual(self.office.context()['training'][0]['id'], task)
        for kind, key in [('ward',ward), ('training',task)]:
            self.change('work-save', item=dict(title='同一标题',related=dict(kind=kind,key=key)))
        self.assertEqual({i['related']['key'] for i in self.office.read()['items']}, {ward,task})
        self.assertEqual(self.office.work_items()['kpis']['pending']['count'], 2)
        self.assertEqual(self.office.work_items()['collection_overdue']['ids'], [])
