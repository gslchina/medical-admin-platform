"""Exercise a packaged local service using temporary private data only.

Usage: python scripts/packaged_smoke.py path/to/MedicalAdmin.exe
       python scripts/packaged_smoke.py --source
"""
import argparse
import base64
import io
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from http.cookiejar import CookieJar
from pathlib import Path
from xml.etree import ElementTree


def renamed_department(exported):
    """Edit one synthetic cell in the actual export using the standard library."""
    buffer=io.BytesIO()
    changed=0
    with zipfile.ZipFile(io.BytesIO(exported)) as source, zipfile.ZipFile(buffer,'w') as output:
        for item in source.infolist():
            raw=source.read(item)
            if item.filename=='xl/worksheets/sheet1.xml':
                worksheet=ElementTree.fromstring(raw)
                for node in worksheet.iter():
                    if node.text=='测试科室':
                        node.text='合成导入科室'
                        changed+=1
                raw=ElementTree.tostring(worksheet,encoding='utf-8')
            output.writestr(item,raw)
    assert changed==1
    return base64.b64encode(buffer.getvalue()).decode('ascii')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('executable',nargs='?')
    parser.add_argument('--source',action='store_true')
    parser.add_argument('--upgrade-from',type=Path,help='Prior source launcher.py for a synthetic upgrade')
    args=parser.parse_args()
    if not args.source and not args.executable:parser.error('executable is required')
    root=Path(__file__).resolve().parents[1]
    if not __debug__:
        parser.error('Run smoke checks with assertions enabled')
    def source_command(launcher):
        return [sys.executable,'-E','-s','-B','-X','utf8',str(launcher.resolve())]
    command=source_command(root/'launcher.py') if args.source else [str(Path(args.executable).resolve())]
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(CookieJar()))
    with tempfile.TemporaryDirectory(prefix='medical test 中文 ') as folder:
        options=['--no-browser','--port',str(port),'--data-dir',folder]
        launch=(source_command(args.upgrade_from) if args.upgrade_from else command)+options
        process=None
        token=''
        def request(path,body=None):
            headers={'X-App-Token':token,'Content-Type':'application/json'}
            data=None if body is None else json.dumps(body).encode()
            with opener.open(urllib.request.Request(base+path,data=data,headers=headers),timeout=10) as response:
                raw=response.read()
                return json.loads(raw) if 'application/json' in response.headers['Content-Type'] else raw
        def start():
            nonlocal process,token
            process=subprocess.Popen(launch)
            deadline=time.monotonic()+40
            while time.monotonic()<deadline:
                if process.poll() is not None:raise AssertionError('Service exited before readiness')
                try:
                    assert request('/api/health')['app']=='medical-admin-platform'
                    status=request('/api/auth/status');token=status['token']
                    request('/api/auth/login' if status['configured'] else '/api/auth/setup',{'password':'smoke-test-password-2026'})
                    token=request('/api/bootstrap')['token']
                    return
                except (OSError,ValueError):time.sleep(.2)
            raise AssertionError('Service did not become ready')
        def stop():
            request('/api/shutdown',{})
            assert process.wait(timeout=15)==0
        def save(kind,data,id=None,effective='2026-01-01'):
            return request('/api/save',{'changes':[{'entity':kind,'data':data,'id':id,'effective':effective}]})['ids'][0]
        try:
            start()
            assert request('/api/state?date=2026-01-01')['stats']['people']==0
            # A second invocation must reuse the instance, not fail binding or create another DB.
            assert subprocess.run(launch,timeout=20).returncode==0
            department=save('departments',dict(name='测试科室',category='临床',status='启用'))
            ward=save('wards',dict(name='测试病区',building='1号楼',floor='3层',status='启用'))
            person=save('people',dict(name='测试人员',employee_no='00001',category='医生',status='在职',department=department,position='无',phone='01000000000'))
            activity_data=dict(person=person,kind='进修',start='2026-01-10',end='2026-01-20',destination='模拟进修',off_duty='脱岗',status='有效')
            activity=save('activities',activity_data)
            assert request('/api/state?date=2026-01-15')['stats']['off_duty']==1
            assert request('/api/state?date=2026-01-21')['stats']['overdue']==1
            save('activities',dict(activity_data,returned='2026-01-22'),activity,'2026-01-22')
            assert request('/api/state?date=2026-01-22')['stats']['off_duty']==0
            save('beds',dict(number='00001',ward=ward,department=department))
            view=request('/api/state?date=2026-01-01')
            assert view['stats']['people']==1 and view['stats']['beds']==1
            if args.upgrade_from:
                stop()
                launch=command+options
                start()
                upgraded=request('/api/state?date=2026-01-01')
                assert upgraded['data']['people'][0]['employee_no']=='00001'
                assert upgraded['data']['beds'][0]['number']=='00001'
                assert request('/api/state?date=2026-01-21')['stats']['overdue']==1
                print('PASS: previous version upgraded and dated history retained')
            html=request('/').decode('utf-8');assert '医务工作台' in html
            assert len(request('/style.css'))>1000 and len(request('/app.js'))>1000
            exported=request('/api/export?entity=people&date=2026-01-01')
            assert zipfile.is_zipfile(io.BytesIO(exported))
            for name in ('technology.js','data-tools.js','workspaces.css'):
                assert len(request('/'+name))>1000
            assert not request('/api/brief/settings')['configured']
            sheet=renamed_department(request('/api/export?entity=departments&date=2026-01-01'))
            preview=request('/api/import/preview',dict(entity='departments',date='2026-01-01',file=sheet))
            assert not preview['errors'] and len(preview['changes'])==1
            assert len(request('/api/state?date=2026-01-01')['data']['departments'])==1
            request('/api/save',dict(changes=preview['changes'],revision=preview['revision'],reason='合成导入'))
            technology=request('/api/technology')
            assert not technology['enabled']
            request('/api/technology',dict(action='catalog',revision=technology['revision'],
                    entry=dict(code='0001',name='合成技术')))
            assert request('/api/technology')['catalog'][0]['code']=='0001'
            backup=request('/api/backup',{})
            raw=request('/api/backup/download?name='+backup['name'])
            assert raw.startswith(b'SQLite format 3')
            save('people',dict(view['data']['people'][0],phone='02000000000'),person,'2026-02-01')
            assert request('/api/state?date=2026-01-01')['data']['people'][0]['phone']=='01000000000'
            assert request('/api/state?date=2026-02-01')['data']['people'][0]['phone']=='02000000000'
            assert request('/api/state?date=2026-02-01')['data']['activities'][0]['current_status']=='已返回'
            # A fresh process must reload retained data from a path with spaces and Chinese characters.
            stop();start()
            assert request('/api/state?date=2026-02-01')['data']['people'][0]['phone']=='02000000000'
            result=request('/api/restore',{'file':base64.b64encode(raw).decode()})
            assert result['before_restore']
            token=request('/api/bootstrap')['token']
            assert request('/api/state?date=2026-02-01')['data']['people'][0]['phone']=='01000000000'
            restored=request('/api/state?date=2026-02-01')['data']
            assert '合成导入科室' in {d['name'] for d in restored['departments']}
            assert restored['people'][0]['employee_no']=='00001' and restored['beds'][0]['number']=='00001'
            assert request('/api/technology')['catalog'][0]['code']=='0001'
            request('/api/auth/logout',{})
            assert not request('/api/auth/status')['authenticated']
            status=request('/api/auth/status');token=status['token']
            request('/api/auth/login',{'password':'smoke-test-password-2026'})
            token=request('/api/bootstrap')['token']
            stop()
            print('PASS: startup, bundled assets, single instance, Unicode paths, data writes, history, XLSX export/preview/import, technology, backup, restart persistence, restore, shutdown')
        finally:
            if process and process.poll() is None:
                process.terminate();process.wait(timeout=10)

if __name__=='__main__':main()
