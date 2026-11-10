import base64
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import urllib.parse
from http.cookiejar import CookieJar
from pathlib import Path
from openpyxl import load_workbook
from medical_admin.db import Store, ClosingConnection
from medical_admin.server import Server
from medical_admin.auth import Auth

class HttpWorkflow(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.temp.name)/'medical.sqlite3')
        self.server=Server(('127.0.0.1',0),self.store)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base='http://127.0.0.1:'+str(self.server.server_port)
        self.cookies=CookieJar()
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(self.cookies))
        self.request('/api/auth/setup',dict(password='test-password-2026'))
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()
    def request(self,path,body=None,token=True,headers=None):
        h={} if headers is None else headers.copy()
        if body is not None:
            h['Content-Type']='application/json'
            if token:h['X-App-Token']=self.server.login_token if path in ('/api/auth/setup','/api/auth/login') else self.server.token
        req=urllib.request.Request(self.base+path,data=None if body is None else json.dumps(body).encode(),headers=h)
        with self.opener.open(req) as r:
            raw=r.read();return json.loads(raw) if 'application/json' in r.headers['Content-Type'] else raw
    def add(self,name):
        return self.request('/api/save',dict(changes=[dict(entity='departments',effective='2026-01-01',data=dict(name=name,category='临床',status='启用'))]))
    def native_form(self,path='/auth/login',password='test-password-2026',token=None,**extra):
        fields=dict(password=password,_token=self.server.login_token if token is None else token)|extra
        request=urllib.request.Request(self.base+path,data=urllib.parse.urlencode(fields).encode(),headers={'Content-Type':'application/x-www-form-urlencoded'})
        with self.opener.open(request) as response:
            return response.url,response.read().decode()
    def test_native_login_redirect_and_cookie_session(self):
        self.cookies.clear()
        url,html=self.native_form()
        self.assertEqual(url,self.base+'/')
        self.assertNotIn('test-password-2026',url)
        self.assertIn('id="content"',html)
        self.assertTrue(self.request('/api/auth/status')['authenticated'])
    def test_native_wrong_password_and_csrf_redirect_without_login(self):
        self.cookies.clear()
        for password,token,code in [('wrong-password',None,'invalid'),('test-password-2026','bad-token','refresh')]:
            url,html=self.native_form(password=password,token=token)
            self.assertEqual(url,self.base+'/?login_error='+code)
            self.assertNotIn(password,html)
            self.assertFalse(self.request('/api/auth/status')['authenticated'])
        request=urllib.request.Request(self.base+'/auth/login',data=urllib.parse.urlencode(dict(password='test-password-2026',_token=self.server.login_token)).encode(),headers={'Content-Type':'application/x-www-form-urlencoded','Origin':'https://other.example'})
        with self.assertRaises(urllib.error.HTTPError) as error:self.opener.open(request)
        self.assertEqual(error.exception.code,403)
    def test_native_setup_requires_matching_passwords(self):
        folder=Path(self.temp.name)/'native-setup';folder.mkdir()
        self.server.auth=Auth(folder);self.cookies.clear()
        url,_=self.native_form('/auth/setup',confirm_password='not-the-same')
        self.assertTrue(url.endswith('login_error=mismatch'))
        self.assertFalse(self.server.auth.path.exists())
        url,_=self.native_form('/auth/setup',confirm_password='test-password-2026')
        self.assertEqual(url,self.base+'/')
        self.assertTrue(self.request('/api/auth/status')['authenticated'])
        url,_=self.native_form('/auth/setup',password='changed-password-2026',confirm_password='changed-password-2026')
        self.assertTrue(url.endswith('login_error=setup'))
        self.server.auth.verify('test-password-2026')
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

    def test_theme_assets_are_available_before_login(self):
        self.cookies.clear()
        html=self.request('/').decode()
        self.assertIn('href="/style.css"',html)
        css=self.request('/style.css').decode()
        self.assertIn('.app-header',css)
        self.assertIn('.login-page',css)
        self.assertIn('departmentWorkspace',self.request('/app.js').decode())

    def test_empty_export_ids_are_an_empty_selection(self):
        self.add('内科')
        for suffix,expected in [('&ids=',1),('',2)]:
            wb=load_workbook(io.BytesIO(self.request('/api/export?entity=departments&date=2026-01-01'+suffix)))
            self.assertEqual(wb.active.max_row,expected);wb.close()

    def test_current_rotation_report_projects_department_and_stage_at_date(self):
        a=self.add('内科')['ids'][0];b=self.add('外科')['ids'][0]
        def save(kind,data):
            return self.request('/api/save',dict(changes=[dict(entity=kind,effective='2026-01-01',data=data)]))['ids'][0]
        person=save('people',dict(employee_no='0001',name='轮转医生',category='医生',department='__unassigned__',position='无',status='在职'))
        for department,start,end in [(a,'2026-01-01','2026-01-31'),(b,'2026-02-01','2026-02-28')]:
            save('rotations',dict(person=person,department=department,start=start,end=end,status='有效'))
        for at,dept,start,end in [('2026-01-15','内科','2026-01-01','2026-01-31'),('2026-02-15','外科','2026-02-01','2026-02-28')]:
            for suffix,expected in [('',3),('&ids='+person,3),('&ids=',2),('&ids=unrelated',2)]:
                wb=load_workbook(io.BytesIO(self.request('/api/report?kind=rotating&date='+at+suffix)))
                self.assertEqual(wb.active.title,'当前轮转人员')
                self.assertEqual(wb.active.max_row,expected)
                if expected==3:
                    headers=[c.value for c in wb.active[2]];row=dict(zip(headers,next(wb.active.iter_rows(min_row=3,values_only=True))))
                    self.assertEqual((row['工号'],row['当前轮转科室'],row['当前阶段开始'],row['当前阶段结束']),('0001',dept,start,end))
                wb.close()
        wb=load_workbook(io.BytesIO(self.request('/api/report?kind=rotating&date=2026-03-01')))
        self.assertEqual(wb.active.max_row,2);wb.close()
    def test_filtered_contacts_export_uses_historical_projection(self):
        department=self.add('内科')['ids'][0]
        def save(kind,data,at='2026-01-01',id=None):
            return self.request('/api/save',dict(changes=[dict(entity=kind,data=data,effective=at,id=id)]))['ids'][0]
        person=save('people',dict(employee_no='0001',name='测试医生',category='医生',department=department,position='无',status='在职',phone='旧号码'))
        raw=self.request('/api/state?date=2026-01-01')['data']['people'][0]
        save('people',dict(raw,phone='新号码'),'2026-02-01',person)
        contact=save('contacts',dict(name='总值班',kind='公用',group='医务科',phone='100',extra='夜间800',status='启用'))
        save('contacts',dict(name='无关',kind='公用',group='后勤',phone='200',status='启用'))
        for at,phone in [('2026-01-01','旧号码'),('2026-02-01','新号码')]:
            raw=self.request('/api/export?entity=contacts&date='+at+'&ids='+person+','+contact)
            wb=load_workbook(io.BytesIO(raw));headers=[c.value for c in wb.active[1]]
            rows=[dict(zip(headers,values)) for values in wb.active.iter_rows(min_row=2,values_only=True)]
            self.assertEqual(len(rows),2)
            self.assertEqual({r['电话名称／个人姓名'] for r in rows},{'测试医生','总值班'})
            self.assertEqual(next(r['手机号／固定电话'] for r in rows if r['电话名称／个人姓名']=='测试医生'),phone)
            wb.close()

    def test_latest_batch_undo_and_stale_revision(self):
        saved=self.add('内科');v=self.request('/api/state?date=2026-01-01')
        self.request('/api/undo',dict(batch=saved['batch'],revision=v['revision']))
        current=self.request('/api/state?date=2026-01-01')
        self.assertEqual(current['stats']['departments'],0)
        self.assertGreater(current['revision'],v['revision'])
    def test_unauthenticated_cannot_read_or_write(self):
        self.add('内科');self.cookies.clear()
        self.assertIn('login-form',self.request('/').decode())
        for path in ['/api/bootstrap','/api/state','/api/history','/api/backups','/api/report','/api/export?entity=people','/api/backup/download?name=anything.sqlite3']:
            with self.subTest(path=path),self.assertRaises(urllib.error.HTTPError) as error:
                self.request(path)
            self.assertEqual(error.exception.code,401)
        for path in ['/api/save','/api/undo','/api/import/preview','/api/restore','/api/backup','/api/shutdown','/api/auth/password']:
            with self.subTest(path=path),self.assertRaises(urllib.error.HTTPError) as error:
                self.request(path,{})
            self.assertEqual(error.exception.code,401)
    def test_first_run_setup_is_required_and_cannot_be_repeated(self):
        first_run=Path(self.temp.name)/'first-run';first_run.mkdir()
        self.server.auth=Auth(first_run);self.cookies.clear()
        self.assertFalse(self.request('/api/auth/status')['configured'])
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/state')
        self.assertEqual(error.exception.code,401)
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/auth/setup',dict(password='short'))
        self.assertEqual(error.exception.code,400)
        self.request('/api/auth/setup',dict(password='first-run-password'))
        self.assertTrue(self.request('/api/auth/status')['authenticated'])
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/auth/setup',dict(password='replacement-password'))
        self.assertEqual(error.exception.code,400)
    def test_logout_revokes_cookie_and_login_requires_token(self):
        cookie=next(iter(self.cookies))
        old_cookie=f'{cookie.name}={cookie.value}'
        self.request('/api/auth/logout',{})
        self.assertFalse(self.request('/api/auth/status')['authenticated'])
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/state',headers={'Cookie':old_cookie})
        self.assertEqual(error.exception.code,401)
        for token,headers in [(False,{}),(True,{'Origin':'https://other.example'})]:
            with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/auth/login',dict(password='test-password-2026'),token,headers)
            self.assertEqual(error.exception.code,403)
        self.request('/api/auth/login',dict(password='test-password-2026'))
        self.assertTrue(self.request('/api/auth/status')['authenticated'])
        self.assertIn('HttpOnly',self._login_cookie_headers())
    def _login_cookie_headers(self):
        request=urllib.request.Request(self.base+'/api/auth/login',data=json.dumps(dict(password='test-password-2026')).encode(),headers={'X-App-Token':self.server.login_token})
        with self.opener.open(request) as response:
            cookie=response.headers['Set-Cookie']
            self.assertIn('SameSite=Strict',cookie)
            return cookie
    def test_restore_does_not_restore_old_password(self):
        self.add('内科');saved=self.request('/api/backup',{})
        raw=self.request('/api/backup/download?name='+saved['name'])
        old_cookie=next(iter(self.cookies)).value
        self.request('/api/auth/password',dict(old_password='test-password-2026',password='replacement-password-2026'))
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/state',headers={'Cookie':'medical_session='+old_cookie})
        self.assertEqual(error.exception.code,401)
        self.request('/api/restore',dict(file=base64.b64encode(raw).decode()))
        self.request('/api/auth/logout',{})
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/auth/login',dict(password='test-password-2026'))
        self.assertEqual(error.exception.code,401)
        self.request('/api/auth/login',dict(password='replacement-password-2026'))
        self.assertEqual(self.request('/api/state?date=2026-01-01')['stats']['departments'],1)
    def test_version_one_backup_is_migrated_and_future_version_rejected(self):
        self.add('内科');saved=self.request('/api/backup',{})
        raw=self.request('/api/backup/download?name='+saved['name'])
        path=Path(self.temp.name)/'legacy.sqlite3';path.write_bytes(raw)
        with sqlite3.connect(path,factory=ClosingConnection) as c:c.execute("UPDATE meta SET value='1' WHERE key='schema'")
        self.request('/api/restore',dict(file=base64.b64encode(path.read_bytes()).decode()))
        self.assertEqual(self.request('/api/state?date=2026-01-01')['stats']['departments'],1)
        with self.store.connect() as c:self.assertEqual(c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0],'4')
        with sqlite3.connect(path,factory=ClosingConnection) as c:c.execute("UPDATE meta SET value='999' WHERE key='schema'")
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/restore',dict(file=base64.b64encode(path.read_bytes()).decode()))
        self.assertEqual(error.exception.code,400)
        self.assertEqual(self.request('/api/state?date=2026-01-01')['stats']['departments'],1)

if __name__=='__main__':unittest.main()
