import argparse
import base64
import io
import json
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
from pathlib import Path
from .db import Store, ValidationError, Conflict, ClosingConnection
from .schema import SCHEMAS
from .excel import workbook, preview, report

STATIC=Path(__file__).parent/'static'
MAX_BODY=16*1024*1024

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,store):
        self.store=store
        self.token=secrets.token_urlsafe(32)
        self.lock=threading.RLock()
        self.backups=store.path.parent/'backups'
        store.daily_backup(self.backups)
        super().__init__(address,Handler)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        # Never log uploaded contents or contact data.
        pass
    def send(self,status,data,ctype='application/json; charset=utf-8',filename=None):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        if filename:self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+urllib.parse.quote(filename))
        self.end_headers();self.wfile.write(data)
    def route(self):
        parts=urllib.parse.urlsplit(self.path)
        return parts.path,dict(urllib.parse.parse_qsl(parts.query))
    def allowed(self):
        port=self.server.server_port
        if self.headers.get('Host') not in (f'127.0.0.1:{port}',f'localhost:{port}'):
            self.send(403,{'error':'只允许本机访问'});return False
        origin=self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{port}',f'http://localhost:{port}'):
            self.send(403,{'error':'请求来源不匹配'});return False
        return True
    def do_GET(self):
        if not self.allowed():return
        try:
            with self.server.lock:
                path,q=self.route();at=q.get('date',date.today().isoformat());store=self.server.store
                if path=='/api/health':return self.send(200,dict(app='medical-admin-platform',version='0.1.0'))
                if path=='/api/bootstrap':return self.send(200,dict(schemas=SCHEMAS,token=self.server.token))
                if path=='/api/state':return self.send(200,store.view(at))
                if path=='/api/history':return self.send(200,store.history(q.get('entity'),q.get('id')))
                if path=='/api/backups':return self.send(200,[dict(name=p.name,size=p.stat().st_size) for p in sorted(self.server.backups.glob('*.sqlite3'),reverse=True)])
                if path=='/api/report':
                    return self.send(200,report(store.view(at),q.get('kind','departments')),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','汇总-'+at+'.xlsx')
                if path=='/api/export':
                    entity=q['entity'];view=store.view(at);rows=view['data'][entity]
                    if entity=='contacts' and q.get('template')!='1':
                        people={p['id']:p for p in view['data']['people']}
                        linked={c['person'] for c in rows if c['person']}
                        rows=[dict(c,name=people[c['person']]['name'],department=people[c['person']]['current_department'],phone=people[c['person']]['phone'],short_phone=people[c['person']]['short_phone']) if c['person'] else c for c in rows]
                        rows += [dict(id=p['id'],name=p['name'],kind='个人',person=p['id'],department=p['current_department'],phone=p['phone'],short_phone=p['short_phone'],status='启用' if p['status']=='在职' else '停用') for p in people.values() if p['id'] not in linked and (p['phone'] or p['short_phone'])]
                    if q.get('ids') is not None:rows=[r for r in rows if r['id'] in q['ids'].split(',')]
                    raw=workbook(entity,rows,view['data'],at,q.get('template')=='1')
                    return self.send(200,raw,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',SCHEMAS[entity]['label']+'-'+at+'.xlsx')
                if path=='/api/backup/download':
                    name=q['name']
                    if Path(name).name!=name or not name.endswith('.sqlite3'):raise ValidationError('备份名称无效')
                    return self.send(200,(self.server.backups/name).read_bytes(),'application/octet-stream',name)
                files={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
                if path in files:
                    name=files[path];mime={'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8'}[name.rsplit('.',1)[1]]
                    return self.send(200,(STATIC/name).read_bytes(),mime)
                self.send(404,dict(error='未找到'))
        except (ValidationError,KeyError,FileNotFoundError) as e:self.send(400,dict(error=str(e)))
        except Exception:self.send(500,dict(error='读取失败，请重试并检查本地文件权限'))
    def do_POST(self):
        if not self.allowed():return
        if self.headers.get('X-App-Token')!=self.server.token:
            return self.send(403,dict(error='请刷新页面后重试'))
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<=0 or size>MAX_BODY:raise ValidationError('请求过大或内容为空')
            body=json.loads(self.rfile.read(size))
            path,q=self.route();store=self.server.store
            with self.server.lock:
                store.daily_backup(self.server.backups)
                if path=='/api/save':
                    result=store.apply(body['changes'],body.get('revision'),body.get('reason','手动维护'),body.get('preview',False))
                elif path=='/api/undo':result=store.undo_batch(body['batch'],body['revision'])
                elif path=='/api/import/preview':
                    result=preview(store,body['entity'],base64.b64decode(body['file'],validate=True),body['date'],body.get('sheet'))
                    with store.connect() as c:result['revision']=store.revision(c)
                elif path=='/api/backup':result={'name':store.backup(self.server.backups).name}
                elif path=='/api/restore':
                    raw=base64.b64decode(body['file'],validate=True)
                    temp=store.path.parent/('restore-'+secrets.token_hex(8)+'.sqlite3')
                    try:
                        temp.write_bytes(raw)
                        with sqlite3.connect(temp.resolve().as_uri()+'?mode=ro',uri=True,factory=ClosingConnection) as check:
                            if check.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValidationError('备份文件损坏')
                            if check.execute("SELECT value FROM meta WHERE key='schema'").fetchone()!=('1',):raise ValidationError('备份版本不支持')
                            expected={'meta','versions','audit'}
                            tables={r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                            if not expected.issubset(tables):raise ValidationError('备份不完整')
                            # Do not restore executable SQLite triggers or views.
                            if check.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone():raise ValidationError('备份包含不支持的对象')
                        candidate=Store(temp)
                        with candidate.connect() as c:
                            for boundary in c.execute('SELECT DISTINCT effective FROM versions').fetchall():
                                candidate.validate_state(candidate.snapshot(c,boundary[0]),boundary[0])
                        saved=store.backup(self.server.backups)
                        # Copy only known data into our own schema, never arbitrary SQLite schema.
                        with candidate.connect() as source,store.connect() as dest:
                            dest.execute('BEGIN IMMEDIATE')
                            dest.execute('DELETE FROM versions');dest.execute('DELETE FROM audit')
                            for row in source.execute('SELECT seq,entity,id,effective,payload,created,reason,batch FROM versions'):
                                dest.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?)',tuple(row))
                            for row in source.execute('SELECT seq,created,action,detail FROM audit'):
                                dest.execute('INSERT INTO audit VALUES(?,?,?,?)',tuple(row))
                            dest.commit()
                        self.server.token=secrets.token_urlsafe(32)
                        result={'before_restore':saved.name,'reload':True}
                    finally:temp.unlink(missing_ok=True)
                elif path=='/api/shutdown':
                    result={'ok':True};threading.Thread(target=self.server.shutdown,daemon=True).start()
                else:return self.send(404,dict(error='未找到'))
            self.send(200,result)
        except Conflict as e:self.send(409,dict(error=str(e)))
        except (ValidationError,KeyError,ValueError,sqlite3.DatabaseError,TypeError) as e:self.send(400,dict(error=str(e)))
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
