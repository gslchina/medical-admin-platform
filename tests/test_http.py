import base64
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from openpyxl import load_workbook
from medical_admin.db import Store
from medical_admin.server import Server

class HttpWorkflow(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.temp.name)/'medical.sqlite3')
        self.server=Server(('127.0.0.1',0),self.store)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base='http://127.0.0.1:'+str(self.server.server_port)
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()
    def request(self,path,body=None,token=True,headers=None):
        h={} if headers is None else headers.copy()
        if body is not None:
            h['Content-Type']='application/json'
            if token:h['X-App-Token']=self.server.token
        req=urllib.request.Request(self.base+path,data=None if body is None else json.dumps(body).encode(),headers=h)
        with self.opener.open(req) as r:
            raw=r.read();return json.loads(raw) if 'application/json' in r.headers['Content-Type'] else raw
    def add(self,name):
        return self.request('/api/save',dict(changes=[dict(entity='departments',effective='2026-01-01',data=dict(name=name,category='临床',status='启用'))]))
    def test_mutation_token_origin_and_host(self):
        for token,headers in [(False,{}),(True,{'Origin':'https://other.example'}),(True,{'Host':'other.example'})]:
            with self.assertRaises(urllib.error.HTTPError) as e:self.request('/api/backup',{},token,headers)
            self.assertEqual(e.exception.code,403)
        self.assertEqual(self.request('/api/health')['app'],'medical-admin-platform')
    def test_full_backup_restore_keeps_pre_restore_copy(self):
        self.add('内科');saved=self.request('/api/backup',{})
        raw=self.request('/api/backup/download?name='+saved['name']);self.add('外科')
        self.assertEqual(self.request('/api/state?date=2026-01-01')['stats']['departments'],2)
        old_token=self.server.token
        result=self.request('/api/restore',dict(file=base64.b64encode(raw).decode()))
        self.assertNotEqual(old_token,self.server.token)
        self.assertTrue((self.server.backups/result['before_restore']).exists())
        self.assertEqual(self.request('/api/state?date=2026-01-01')['stats']['departments'],1)
    def test_invalid_restore_preserves_data(self):
        self.add('内科')
        with self.assertRaises(urllib.error.HTTPError):self.request('/api/restore',dict(file=base64.b64encode(b'bad').decode()))
        self.assertEqual(self.request('/api/state?date=2026-01-01')['stats']['departments'],1)
    def test_report_and_template_are_real_workbooks(self):
        self.add('内科')
        raw=self.request('/api/report?kind=departments&date=2026-01-01')
        wb=load_workbook(io.BytesIO(raw));self.assertEqual(wb.active['A3'].value,'内科');wb.close()
        raw=self.request('/api/export?entity=people&template=1&date=2026-01-01')
        wb=load_workbook(io.BytesIO(raw));self.assertEqual(wb.active['A1'].value,'工号');wb.close()
    def test_latest_batch_undo_and_stale_revision(self):
        saved=self.add('内科');v=self.request('/api/state?date=2026-01-01')
        self.request('/api/undo',dict(batch=saved['batch'],revision=v['revision']))
        current=self.request('/api/state?date=2026-01-01')
        self.assertEqual(current['stats']['departments'],0)
        self.assertGreater(current['revision'],v['revision'])

if __name__=='__main__':unittest.main()
