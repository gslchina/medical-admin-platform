"""The training ledger uses the same authenticated session, write gate and full restore as office."""
import base64
import sqlite3
import unittest
from urllib.error import HTTPError
from urllib.request import Request

import test_http


class TrainingHTTP(unittest.TestCase):
    request = test_http.HttpWorkflow.request
    tearDown = test_http.HttpWorkflow.tearDown

    def setUp(self):
        test_http.HttpWorkflow.setUp(self)
        self.dept = test_http.HttpWorkflow.add(self,'合成康复科')['ids'][0]
        self.day = self.store.timestamp()[:10]

    def action(self, action, **body):
        value = dict(revision=self.request('/api/training')['revision'],action=action,**body)
        return self.request('/api/training',value)

    def errors(self, status, path, *args, **kw):
        with self.assertRaises(HTTPError) as caught:
            self.request(path,*args,**kw)
        with caught.exception as response:self.assertEqual(response.code,status)

    def test_authenticated_revision_token_and_download(self):
        rev = self.request('/api/training')['revision']
        body = dict(revision=rev,action='task',entry=dict(title='合成离线培训',department=self.dept))
        self.errors(403,'/api/training',body,token=False)
        self.errors(400,'/api/training',dict(body,revision=True))
        self.errors(400,'/api/training',[])
        key = self.request('/api/training',body)['id']
        self.errors(409,'/api/training',body)
        self.errors(400,'/api/training/summary?start=2026-08-01&end=2026-07-31')
        self.errors(400,'/api/training',dict(action='upload',revision=rev+1,id=key,slot='课件',
                                            file='QQ==',name='fake.png'))
        result = self.action('upload',id=key,slot='通知',name='通知.txt',file='QQ==')
        path = '/api/training/file?id='+result['file_id']
        self.assertEqual(self.request(path),b'A')
        with self.opener.open(Request(self.base+path+'&view=1')) as file:
            self.assertEqual(file.headers.get_content_type(),'text/plain')
            self.assertIsNone(file.headers.get('Content-Disposition'))
        self.errors(400,path.replace('/training/','/office/'))
        self.cookies.clear()
        for url in ('/api/training',path,'/api/training/summary?start=2026-07-01&end=2026-07-31'):
            self.errors(401,url)
        self.errors(401,'/api/training',body)

    def test_restore_original_and_rollback_before_first_use(self):
        def restore(path):
            return self.request('/api/restore',dict(file=base64.b64encode(path.read_bytes()).decode()))
        first = self.action('task',entry=dict(title='培训甲',department=self.dept,materials=['通知']))
        old = self.server.backups/first['before_migration']
        key = first['id']
        sid = self.action('session',id=key,entry=dict(date=self.day,count=18))['session_id']
        for session in ('',sid):
            self.action('upload',id=key,session=session,slot='签到' if session else '通知',
                        file=base64.b64encode((session or 'notice').encode()).decode(),name='证据.txt')
        before = self.request('/api/training')
        backup = self.store.backup(self.server.backups)
        self.action('task',id=key,entry=dict(title='修订后'))
        damaged = self.store.backup(self.server.backups)
        db = sqlite3.connect(damaged)
        try:
            db.execute("UPDATE training_files SET content=x'00'")
            db.commit()
        finally:
            db.close()
        self.errors(400,'/api/restore',dict(file=base64.b64encode(damaged.read_bytes()).decode()))
        self.assertEqual(self.request('/api/training')['items'][0]['title'],'修订后')
        saved = restore(backup)
        self.assertTrue((self.server.backups/saved['before_restore']).is_file())
        self.assertEqual(before,self.request('/api/training'))
        for info in before['files']:
            self.assertEqual(self.request('/api/training/file?id='+info['id']), (info['session'] or 'notice').encode())
        month = self.request(f'/api/training/summary?start={self.day}&end={self.day}')
        self.assertEqual((month['events'],month['visits']),(1,18))
        restore(old)
        empty = self.request('/api/training')
        self.assertFalse(empty['enabled'])
        self.assertEqual((empty['items'],empty['files']),([],[]))
        self.errors(400,'/api/training/file?id='+before['files'][0]['id'])
        self.store.check_backup(self.store.backup(self.server.backups),for_restore=True)
        self.action('task',entry=dict(title='重新建立',department=self.dept))
        self.assertEqual(len(self.request('/api/training')['items']),1)
