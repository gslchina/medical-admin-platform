"""Only minimal audit summaries may leave the local service."""
import json
from pathlib import Path
import tempfile
import unittest

from medical_admin.db import Store, ValidationError
from medical_admin.office import Office


class HistoryAndMigration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name)/'synthetic.sqlite3')

    def test_history_cursor_and_opaque_audit_details(self):
        self.store.apply([dict(entity='departments',effective='2026-01-01',
            data=dict(name=f'合成{i}',category='临床',status='启用')) for i in range(61)])
        first = self.store.audit_page(entity='departments')
        self.assertTrue(first['more'])
        self.assertEqual(len(first['items']),50)
        cursor = str(first['items'][-1]['seq'])
        second = self.store.audit_page(entity='departments',before=cursor)
        self.assertFalse(second['more'])
        self.assertEqual(len({r['id'] for r in first['items']+second['items']}),61)
        with self.store.connect() as conn:
            conn.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                (self.store.timestamp(),'日常办公',json.dumps({'action':'upload','file':'private-name-synthetic'})))
        result = self.store.audit_page(mode='audit')
        self.assertNotIn('private-name-synthetic',json.dumps(result))
        self.assertNotIn('detail',result['items'][0])
        for kw in [dict(entity='nope'),dict(mode='files'),dict(before='-1'),dict(before='00000000x')]:
            with self.assertRaises(ValidationError):
                self.store.audit_page(**kw)

    def test_legacy_unmapped_receipt_is_blocked_without_silent_loss(self):
        dep, = self.store.apply([dict(entity='departments',effective='2020-01-01',
            data=dict(name='合成科',category='临床',status='启用'))])['ids']
        service = Office(self.store)
        raw = dict(id='legacy',title='合成收件',date='2026-01-01',status='待处理',priority='中',
                   kind='collections',targets=[dep],received={'source-key':'2025-12-31T12:00:00'})
        body = dict(backup=dict(version=1,items=[raw]),revision=service.read()['revision'])
        preview = service.preview_import(body,b'synthetic')
        self.assertTrue(preview['report']['blocked'])
        self.assertNotIn('preview_token',preview)
        self.assertEqual(service.read()['items'],[])
        body['mappings'] = {'legacy':{'targets':[dep],'target_ids':{'source-key':dep}}}
        preview = service.preview_import(body,b'synthetic')
        self.assertEqual(preview['items'][0]['received'],{dep:raw['received']['source-key']})
        result = service.confirm_import(body|dict(preview_token=preview['preview_token']),b'synthetic')
        self.assertEqual(result['items'][0]['received'],preview['items'][0]['received'])
