import argparse
import base64
import io
import json
import logging
import fnmatch
import stat
import time
import os
import secrets
import sqlite3
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path
from .db import Store, ValidationError, Conflict
from .attachments import Attachments, response_type
from .office import Consultations, Office, Training, brief_docx
from .technology import Technology
from .quality import Quality, READ as QUALITY_READ
from .backup import BackupManager, COPY_ERRORS
from .brief import BriefService, complete, FIXED_CHECK, UNAVAILABLE
from .migrations import business_modules, migrate_office, migrate_office_workflow, restore_migration_metadata, restore_sequences
from .modules import ENTRY_POINTS, MIME, REVIEW_ROUTES, STATIC_ROUTES
from .schema import SCHEMAS
from .excel import workbook, preview, report
from .auth import Auth, LoginRequired, RateLimited, COOKIE, IDLE_SECONDS, MAX_SESSION_SECONDS

STATIC=Path(__file__).parent/'static'
MAX_BODY=16*1024*1024
TARGET_CSP="default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-src 'self'"

ACTIVITY_PATH = '/api/auth/activity'
ACTIVITY_INTERVAL_SECONDS = 60
LOCKED_LOGIN_NOTICE = (
    '<p id="login-locked-notice" class="login-description" role="status">'
    '工作台已锁定。未提交的草稿已丢弃。</p>'
).encode('utf-8')


def download_disposition(filename):
    name=str(filename).replace('\\','/').rsplit('/',1)[-1]
    name=''.join(c for c in name if ord(c)>=32 and ord(c)!=127).replace('"','_').strip()
    if name in ('','.','..'):name='attachment'
    fallback=''.join(c if 32<=ord(c)<127 else '_' for c in name)
    return 'attachment; filename="'+fallback+'"; filename*=UTF-8\'\''+urllib.parse.quote(name,safe='')

LOGGER=logging.getLogger(__name__)


def cleanup_stream_restore(path):
    # Handles are already closed. At most four 0.2s waits; never log data/paths.
    for attempt in range(5):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError:
            if attempt<4:time.sleep(0.2)
    LOGGER.warning('Streaming restore cleanup pending: %s',path.name)


def sweep_stale_restores(store):
    # Direct children only; never traverse backups or follow symbolic links.
    # A case-insensitive volume can return a different spelling for the open DB.
    try:
        active = store.path.stat()
    except OSError:
        LOGGER.warning('Restore temporary sweep skipped: database identity unavailable')
        return
    cutoff=time.time()-60
    removed=failed=0
    for path in store.path.parent.iterdir():
        if path==store.path or not fnmatch.fnmatchcase(path.name,'restore-*.sqlite3'):continue
        try:
            info=path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_mtime>=cutoff
                or os.path.samestat(info, active)
                or getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)):
                continue
            path.unlink();removed+=1
        except FileNotFoundError:pass
        except OSError:failed+=1
    LOGGER.log(logging.WARNING if failed else logging.INFO,
        'Restore temporary sweep: removed=%d failed=%d',removed,failed)


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,store):
        self.store=store
        sweep_stale_restores(store)
        self.token=secrets.token_urlsafe(32)
        self.office_import_key=secrets.token_bytes(32)
        self.lock=threading.RLock()
        self.auth=Auth(store.path.parent)
        self.login_token=secrets.token_urlsafe(32)
        self.backups=store.path.parent/'backups'
        self.brief=BriefService(store)
        self.backup_manager=BackupManager(store,self.backups)
        try:
            self.backup_manager.ensure_daily()
        except COPY_ERRORS:
            LOGGER.warning('Daily backup unavailable. Writes require a new verified copy.')
        super().__init__(address,Handler)

class ClientDisconnected(Exception):
    """The current request can no longer receive a complete body or send a reply."""


class ClientStream:
    """Only translate disconnects originating in request socket operations."""
    def __init__(self, stream):
        self.stream = stream

    def call(self, operation, *args):
        try:
            return operation(*args)
        except OSError as error:
            if (isinstance(error, (BrokenPipeError, ConnectionAbortedError, ConnectionResetError))
                    or getattr(error, 'winerror', None) in (10053, 10054)):
                raise ClientDisconnected from error
            raise

    def readline(self, size=-1):
        return self.call(self.stream.readline, size)

    def read(self, size):
        data = self.call(self.stream.read, size)
        # The handler uses buffered, sized reads against a declared Content-Length.
        if len(data) != size:
            raise ClientDisconnected
        return data

    def write(self, data):
        return self.call(self.stream.write, data)

    def flush(self):
        return self.call(self.stream.flush)


class Handler(BaseHTTPRequestHandler):
    @property
    def backups(self):
        """Embedders may provide only a store and folder. Always enforce daily backups."""
        if not hasattr(self.server,'backup_manager'):
            self.server.backup_manager=BackupManager(self.server.store,self.server.backups)
        return self.server.backup_manager

    def handle_one_request(self):
        reader, writer = self.rfile, self.wfile
        self.rfile, self.wfile = ClientStream(reader), ClientStream(writer)
        try:
            super().handle_one_request()
        except ClientDisconnected:
            self.close_connection = True
        finally:
            self.rfile, self.wfile = reader, writer


    def send_error(self, code, message=None, explain=None):
        # Early parser errors otherwise retain the headerless HTTP/0.9 default.
        if self.request_version == 'HTTP/0.9':
            self.request_version = 'HTTP/1.0'
        super().send_error(code, message, explain)
    def end_headers(self):
        # Also covers native 303 and BaseHTTPRequestHandler.send_error branches.
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        # Chrome native form POST sends Origin:null with no-referrer.
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('Content-Security-Policy',TARGET_CSP)
        super().end_headers()
    def log_message(self,fmt,*args):
        # Never log uploaded contents or contact data.
        pass
    def send(self,status,data,ctype='application/json; charset=utf-8',filename=None,cookie=None):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(data)))
        if filename is not None:self.send_header('Content-Disposition',download_disposition(filename))
        if cookie is not None:
            value=f'{COOKIE}={cookie}; HttpOnly; SameSite=Strict; Path=/'
            if not cookie:value+='; Max-Age=0'
            self.send_header('Set-Cookie',value)
        self.end_headers();self.wfile.write(data)
    def route(self):
        parts=urllib.parse.urlsplit(self.path)
        return parts.path,dict(urllib.parse.parse_qsl(parts.query,keep_blank_values=True))
    def login_redirect(self, error=None, cookie=None):
        # A native form navigates on 303; no JSON response bridge is needed.
        self.send_response(303)
        self.send_header('Location','/?login_error='+error if error else '/')
        self.send_header('Content-Length','0')
        if cookie is not None:
            self.send_header('Set-Cookie',f'{COOKIE}={cookie}; HttpOnly; SameSite=Strict; Path=/')
        self.end_headers()
    def login_form(self, path):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=16384 or self.headers.get_content_type()!='application/x-www-form-urlencoded':
                raise ValidationError('登录表单无效')
            form=urllib.parse.parse_qs(self.rfile.read(size).decode('utf-8'),keep_blank_values=True,max_num_fields=8)
            def field(key):
                values=form.get(key,[])
                return values[0] if len(values)==1 else ''
            with self.server.lock:
                if not secrets.compare_digest(field('_token').encode(),self.server.login_token.encode()):
                    return self.login_redirect('refresh')
                if path=='/auth/setup':
                    if field('password')!=field('confirm_password'):
                        return self.login_redirect('mismatch')
                    token=self.server.auth.setup(field('password'))
                else:token=self.server.auth.login(field('password'))
            return self.login_redirect(cookie=token)
        except RateLimited:return self.login_redirect('limited')
        except LoginRequired:return self.login_redirect('invalid')
        except (ValidationError,ValueError,TypeError):return self.login_redirect('setup' if path=='/auth/setup' else 'refresh')
        except OSError:return self.login_redirect('storage')
    def session(self):
        try:
            cookie=SimpleCookie(self.headers.get('Cookie',''))
            return cookie[COOKIE].value if COOKIE in cookie else ''
        except Exception:
            return ''
    def require_login(self, *, touch=False):
        if not self.server.auth.authenticated(self.session(), touch=touch):
            raise LoginRequired('请先登录，或登录已过期')

    def session_deadlines(self, token):
        started, last_active = self.server.auth.sessions[token]
        now = time.monotonic()
        return dict(idle_remaining_ms=max(0, int((IDLE_SECONDS - (now - last_active)) * 1000)),
                    absolute_remaining_ms=max(0, int((MAX_SESSION_SECONDS - (now - started)) * 1000)))

    def acknowledge_activity(self):
        # The caller has validated the session while holding the server lock.
        token = self.session()
        _, last_active = self.server.auth.sessions[token]
        if time.monotonic() - last_active >= ACTIVITY_INTERVAL_SECONDS:
            self.require_login(touch=True)
        return dict(authenticated=True, session=self.session_deadlines(token))

    def allowed(self):
        port=self.server.server_port
        hosts=self.headers.get_all('Host',[])
        if len(hosts)!=1 or hosts[0] not in (f'127.0.0.1:{port}',f'localhost:{port}'):
            self.send(403,{'error':'只允许本机访问'});return False
        origins=self.headers.get_all('Origin',[])
        if len(origins)>1 or (origins and origins[0] not in (f'http://127.0.0.1:{port}',f'http://localhost:{port}')):
            self.send(403,{'error':'请求来源不匹配'});return False
        return True
    def do_GET(self):
        if not self.allowed():return
        try:
            with self.server.lock:
                path,q=self.route();at=q.get('date',date.today().isoformat());store=self.server.store
                if path=='/api/health':return self.send(200,dict(app='medical-admin-platform',version='0.1.0'))
                if path=='/locked':
                    # Keep the native login form and add only the fixed session notice.
                    login = (STATIC / 'login.html').read_bytes()
                    form_start = b'<form id="login-form"'
                    page = login.replace(form_start, LOCKED_LOGIN_NOTICE + form_start, 1)
                    return self.send(200, page, 'text/html; charset=utf-8')
                if path=='/api/auth/status':
                    token = self.session()
                    authenticated = self.server.auth.authenticated(token)
                    status = dict(configured=self.server.auth.credentials is not None,
                                  authenticated=authenticated, token=self.server.login_token)
                    if authenticated:
                        status['session'] = self.session_deadlines(token)
                    return self.send(200, status)
                if path.startswith('/api/'):
                    self.require_login()
                if path=='/api/bootstrap':
                    return self.send(200, dict(schemas=SCHEMAS, token=self.server.token,
                                               workspaces=ENTRY_POINTS,
                                               backupModules=[m.label for m in business_modules()],
                                               session=self.session_deadlines(self.session())))
                if path=='/api/quality/overview':
                    return self.send(200,Quality(store).change({'action': 'overview'}))
                if path=='/api/consultations':
                    return self.send(200,Consultations(store).read(q.get('month','')))
                if path=='/api/technology':
                    return self.send(200,Technology(store).read(q.get('on',''),q.get('year','')))
                if path=='/api/training':return self.send(200,Training(store).read())
                if path=='/api/training/summary':
                    return self.send(200,Training(store).summary(q.get('start'),q.get('end'),q.get('department','')))
                if path in ('/api/office/file','/api/training/file'):
                    key=q.get('id','')
                    file=Training(store).file(key) if path=='/api/training/file' else Attachments(store).get(key)
                    mime,inline=response_type(file,q.get('view')=='1')
                    if inline:
                        return self.send(200,file['content'],mime)
                    return self.send(200,file['content'],mime,file['name'])
                if path=='/api/office/context':return self.send(200,Office(store).context())
                if path=='/api/office/work-items':
                    return self.send(200,Office(store).work_items())
                if path=='/api/office/work-items/summary':
                    summary=Office(store).work_item_summary(q.get('start'),q.get('end'),owner=q.get('owner'),
                                                            person=q.get('person'),department=q.get('department'),tag=q.get('tag'))
                    return self.send(200,summary)
                if path=='/api/office':return self.send(200,Office(store).read())
                if path=='/api/state':return self.send(200,store.view(at))
                if path=='/api/history':return self.send(200,store.history(q.get('entity'),q.get('id')))
                if path=='/api/audit':
                    return self.send(200,store.audit_page(mode=q.get('mode','history'),before=q.get('before',''),
                                                          entity=q.get('entity','')))
                if path=='/api/backups':
                    return self.send(200,self.backups.listing())
                if path=='/api/brief/settings':
                    return self.send(200,self.server.brief.public())
                if path=='/api/backup/status':
                    return self.send(200,self.backups.status())
                if path in ('/api/report','/api/export'):
                    ids=q['ids'].split(',') if 'ids' in q else None
                    return self.send_excel(path,q,ids)
                if path=='/api/backup/download':
                    name=q['name']
                    with self.backups.download(name,packed=q.get('packed')=='1') as file:
                        self.require_login()
                        with file.open('rb') as stream:
                            self.send_response(200)
                            self.send_header('Content-Type','application/octet-stream')
                            self.send_header('Content-Disposition',download_disposition(name))
                            self.send_header('Content-Length',str(os.fstat(stream.fileno()).st_size))
                            self.end_headers()
                            while chunk:=stream.read(1024*1024):
                                self.wfile.write(chunk)
                        return
                if path=='/':
                    name = 'index.html' if self.server.auth.authenticated(self.session()) else 'login.html'
                    return self.send(200, (STATIC / name).read_bytes(), MIME['.html'])
                relative = STATIC_ROUTES.get(path) or REVIEW_ROUTES.get(path)
                if relative:
                    asset = STATIC.parent.parent / relative
                    return self.send(200, asset.read_bytes(), MIME[asset.suffix])
                self.send(404,dict(error='未找到'))
        except LoginRequired as e:self.send(401,dict(error=str(e)))
        except (ValidationError,KeyError,FileNotFoundError) as e:self.send(400,dict(error=str(e)))
        except ClientDisconnected:raise
        except Exception:self.send(500,dict(error='读取失败，请重试并检查本地文件权限'))

    def send_excel(self,path,options,ids):
        at=options.get('date',date.today().isoformat())
        view=self.server.store.view(at)
        if path=='/api/report':
            raw=report(view,options.get('kind','departments'),ids)
            filename='汇总-'+at+'.xlsx'
        else:
            entity=options['entity']
            rows=view['data'][entity]
            template=options.get('template')=='1'
            if entity=='contacts' and not template:
                rows=view['contact_directory']
            if ids is not None:
                selected=set(ids)
                rows=[row for row in rows if row['id'] in selected]
            raw=workbook(entity,rows,view['data'],at,template)
            filename=SCHEMAS[entity]['label']+'-'+at+'.xlsx'
        return self.send(200,raw,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',filename)

    def restore_database(self,temp):
        store=self.server.store
        store.check_backup(temp, for_restore=True)
        candidate=Store(temp)
        with candidate.connect() as c:
            physical_version=candidate.schema_version(c)
        saved=store.backup(self.server.backups)
        # Copy only known data into our own schema, never arbitrary SQLite schema.
        with candidate.connect() as source,store.connect() as dest:
            dest.execute('BEGIN IMMEDIATE')
            dest.execute("UPDATE meta SET value=? WHERE key='schema'",(physical_version,))
            dest.execute('DELETE FROM versions');dest.execute('DELETE FROM audit')
            for row in source.execute('SELECT seq,entity,id,effective,payload,created,reason,batch FROM versions'):
                dest.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?)',tuple(row))
            for row in source.execute('SELECT seq,created,action,detail FROM audit'):
                dest.execute('INSERT INTO audit VALUES(?,?,?,?)',tuple(row))
            Office(store).restore_into(source,dest)
            restore_migration_metadata(source,dest)
            restore_sequences(source,dest)
            dest.commit()
        self.server.token=secrets.token_urlsafe(32)
        self.server.office_import_key=secrets.token_bytes(32)
        if hasattr(self.server,'brief'):
            self.server.brief.reviews.clear()
        store.rotate_building_migration_confirmation()
        return {'before_restore':saved.name,'reload':True}
    def restore_file_upload(self,size):
        temp=self.server.store.path.parent/('restore-'+secrets.token_hex(8)+'.sqlite3')
        try:
            with temp.open('xb') as target:
                remaining=size
                while remaining:
                    chunk=self.rfile.read(min(1024*1024,remaining))
                    target.write(chunk);remaining-=len(chunk)
            with self.server.lock:
                self.require_login()
                if self.headers.get('X-App-Token')!=self.server.token:
                    status,result=403,dict(error='请刷新页面后重试')
                else:
                    status,result=200,self.restore_database(temp)
        finally:cleanup_stream_restore(temp)
        self.send(status,result)
    def call_brief(self,path,body):
        # Never hold the business write lock while waiting for an optional provider.
        session=self.session()
        with self.server.lock:
            self.require_login()
            if self.headers.get('X-App-Token')!=self.server.token:
                return self.send(403,dict(error='请刷新页面后重试'))
            if path=='/api/brief/test':
                if body!={}:raise ValidationError('测试连接仅可使用固定内容')
                config=self.server.brief.configured()
                messages=[dict(role='user',content=FIXED_CHECK)]
            else:
                config,messages=self.server.brief.authorize(session,body)
        if path=='/api/brief/test':
            for _ in complete(config,messages,stream=False):
                pass
            with self.server.lock:self.require_login()
            return self.send(200,dict(ok=True))
        self.send_response(200)
        self.send_header('Content-Type','application/x-ndjson; charset=utf-8')
        self.send_header('Connection','close')
        self.close_connection=True
        self.end_headers()

        def send_event(**event):
            self.wfile.write((json.dumps(event,ensure_ascii=False)+'\n').encode('utf-8'))
            self.wfile.flush()

        stream=complete(config,messages)
        try:
            for chunk in stream:
                with self.server.lock:
                    if (not self.server.auth.authenticated(session,touch=False)
                            or self.headers.get('X-App-Token')!=self.server.token):
                        return
                send_event(delta=chunk)
            send_event(done=True)
        except ClientDisconnected:raise
        except Exception:
            # Do not pass remote response bodies, tokens, endpoints or exception text to the page.
            send_event(error=UNAVAILABLE)
        finally:
            stream.close()

    def do_POST(self):
        if not self.allowed():return
        if self.route()[0] in ('/auth/login','/auth/setup'):
            return self.login_form(self.route()[0])
        try:
            path,q=self.route();store=self.server.store
            public_auth=path in ('/api/auth/setup','/api/auth/login')
            expected=self.server.login_token if public_auth else self.server.token
            with self.server.lock:
                if not public_auth:
                    self.require_login()
                if self.headers.get('X-App-Token')!=expected:
                    return self.send(403,dict(error='请刷新页面后重试'))
            size=int(self.headers.get('Content-Length','0'))
            if path=='/api/restore' and self.headers.get_content_type()=='application/octet-stream':
                if size<=0:raise ValidationError('请选择有效备份文件')
                return self.restore_file_upload(size)
            if size<=0 or size>(256*1024*1024 if path=='/api/restore' else MAX_BODY):raise ValidationError('请求过大或内容为空')
            body=json.loads(self.rfile.read(size))
            if path in ('/api/brief/test','/api/brief/generate'):
                return self.call_brief(path,body)
            with self.server.lock:
                # A restore or logout may have completed while we read the body.
                if not public_auth:
                    self.require_login()
                    if self.headers.get('X-App-Token')!=self.server.token:
                        return self.send(403,dict(error='请刷新页面后重试'))
                if path == ACTIVITY_PATH:
                    if body != {}:
                        raise ValidationError('活动请求体须为空对象')
                    return self.send(200, self.acknowledge_activity())
                if path=='/api/brief/settings':
                    return self.send(200,self.server.brief.save(body))
                if path=='/api/brief/preview':
                    return self.send(200,self.server.brief.preview(self.session(),body))
                if path=='/api/consultations/file':
                    data,mime,filename=Consultations(store).file(body)
                    self.require_login()
                    return self.send(200,data,mime,filename)
                if path=='/api/office/brief.docx':
                    if not isinstance(body,dict):raise ValidationError('导出参数无效')
                    return self.send(200,brief_docx(body.get('text')),
                                     'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                                     '医务工作简报.docx')
                if path in ('/api/report','/api/export'):
                    if not isinstance(body,dict):
                        raise ValidationError('导出参数无效')
                    ids=body.get('ids')
                    if ids is not None and (not isinstance(ids,list) or not all(isinstance(i,str) for i in ids)):
                        raise ValidationError('导出记录编号无效')
                    return self.send_excel(path,body,ids)
                auth=self.server.auth
                if path=='/api/auth/setup':
                    session=auth.setup(body.get('password'))
                    return self.send(200,dict(ok=True),cookie=session)
                if path=='/api/auth/login':
                    session=auth.login(body.get('password'))
                    return self.send(200,dict(ok=True),cookie=session)
                if path=='/api/auth/logout':
                    self.server.brief.reviews.pop(self.session(),None)
                    auth.logout(self.session())
                    return self.send(200,dict(ok=True),cookie='')
                if path=='/api/auth/password':
                    session=auth.change_password(body.get('old_password'),body.get('password'))
                    if hasattr(self.server,'brief'):
                        self.server.brief.reviews.clear()
                    return self.send(200,dict(ok=True),cookie=session)
                if path=='/api/buildings/migrate/preview':
                    return self.send(200,store.preview_building_migration(body.get('mappings',[])))
                if path=='/api/buildings/migrate/confirm':
                    result=store.migrate_buildings(body.get('mappings',[]),body.get('confirmation'),
                                                   folder=self.server.backups)
                    return self.send(200,result)
                if path=='/api/office/work-items/migrate':
                    result=migrate_office_workflow(store,body.get('revision'),folder=self.server.backups,
                                                   preview=body.get('preview') is True)
                    return self.send(200,result)
                if path=='/api/office/migrate':
                    result=migrate_office(store,body.get('revision'),folder=self.server.backups,
                                          preview=body.get('preview') is True)
                    return self.send(200,result)
                if path=='/api/office/import/preview':
                    return self.send(200,Office(store).preview_import(body,self.server.office_import_key))
                if path=='/api/office/import/confirm':
                    result=Office(store).confirm_import(body,self.server.office_import_key,folder=self.server.backups)
                    return self.send(200,result)
                if path=='/api/office' and body.get('action') in ('preview','import'):
                    return self.send(200,Office(store).change(body))
                if path=='/api/quality':
                    if not isinstance(body,dict):
                        raise ValidationError('请核对病历质控请求')
                    if not isinstance(body.get('action'), str) or body['action'] not in QUALITY_READ:
                        self.backups.ensure_daily()
                    return self.send(200,Quality(store).change(body,folder=self.server.backups))
                if path=='/api/backup/settings':
                    return self.send(200,self.backups.configure(body))
                self.backups.ensure_daily()
                if path=='/api/consultations':
                    result=Consultations(store).change(body,folder=self.server.backups)
                elif path=='/api/technology':
                    result=Technology(store).change(body,folder=self.server.backups)
                elif path=='/api/training':
                    if not isinstance(body,dict):raise ValidationError('培训请求无效')
                    result=Training(store).change(body,folder=self.server.backups)
                elif path=='/api/office':
                    result=Office(store).change(body)
                elif path=='/api/save':
                    result=store.apply(body['changes'],body.get('revision'),body.get('reason','手动维护'),body.get('preview',False))
                elif path=='/api/undo':result=store.undo_batch(body['batch'],body['revision'])
                elif path=='/api/import/preview':
                    result=preview(store,body['entity'],base64.b64decode(body['file'],validate=True),body['date'],body.get('sheet'))
                    with store.connect() as c:result['revision']=store.revision(c)
                elif path=='/api/backup':
                    snapshot=store.backup(self.server.backups)
                    self.backups.publish(snapshot)
                    result={'name':snapshot.name}
                elif path=='/api/restore':
                    raw=base64.b64decode(body['file'],validate=True)
                    temp=store.path.parent/('restore-'+secrets.token_hex(8)+'.sqlite3')
                    try:
                        temp.write_bytes(raw)
                        result=self.restore_database(temp)
                    finally:temp.unlink(missing_ok=True)
                elif path=='/api/shutdown':
                    result={'ok':True};threading.Thread(target=self.server.shutdown,daemon=True).start()
                else:return self.send(404,dict(error='未找到'))
            self.send(200,result)
        except LoginRequired as e:self.send(401,dict(error=str(e)))
        except RateLimited as e:self.send(429,dict(error=str(e)))
        except Conflict as e:self.send(409,dict(error=str(e)))
        except (ValidationError,KeyError,ValueError,sqlite3.DatabaseError,TypeError) as e:self.send(400,dict(error=str(e)))
        except ClientDisconnected:raise
        except Exception:self.send(500,dict(error='保存失败；原有资料未被覆盖，请检查磁盘空间及文件权限'))

def default_data_dir():
    # App bundles can be read-only or replaced on upgrade. Keep user data outside.
    if sys.platform == 'darwin' and getattr(sys, 'frozen', False):
        return Path.home()/'Library'/'Application Support'/'MedicalAdmin'
    root=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent.parent
    return root/'data'

def main():
    p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,default=default_data_dir());p.add_argument('--port',type=int,default=8765);p.add_argument('--no-browser',action='store_true');args=p.parse_args()
    url=f'http://127.0.0.1:{args.port}'
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url+'/api/health',timeout=1) as r:
            if json.load(r).get('app')=='medical-admin-platform':
                if not args.no_browser:webbrowser.open(url)
                print('已有实例运行');return
    except Exception:pass
    store=Store(args.data_dir/'medical.sqlite3')
    try:server=Server(('127.0.0.1',args.port),store)
    except OSError as exc:
        print('无法启动本地服务：'+str(exc)+'。请检查权限或使用 --port 指定其他端口。');raise RuntimeError('本地服务启动失败') from exc
    print('医务管理平台已启动；数据目录：'+str(args.data_dir.resolve()),flush=True)
    if not args.no_browser:threading.Timer(.4,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
