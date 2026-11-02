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


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('executable',nargs='?')
    parser.add_argument('--source',action='store_true')
    args=parser.parse_args()
    if not args.source and not args.executable:parser.error('executable is required')
    root=Path(__file__).resolve().parents[1]
    command=[sys.executable,str(root/'launcher.py')] if args.source else [str(Path(args.executable).resolve())]
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(CookieJar()))
    with tempfile.TemporaryDirectory(prefix='medical test 中文 ') as folder:
        launch=command+['--no-browser','--port',str(port),'--data-dir',folder]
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
            html=request('/').decode('utf-8');assert '医务工作台' in html
            assert len(request('/style.css'))>1000 and len(request('/app.js'))>1000
            exported=request('/api/export?entity=people&date=2026-01-01')
            assert zipfile.is_zipfile(io.BytesIO(exported))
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
            request('/api/auth/logout',{})
            assert not request('/api/auth/status')['authenticated']
            status=request('/api/auth/status');token=status['token']
            request('/api/auth/login',{'password':'smoke-test-password-2026'})
            token=request('/api/bootstrap')['token']
            stop()
            print('PASS: startup, bundled assets, single instance, Unicode paths, data writes, history, XLSX, backup, restart persistence, restore, shutdown')
        finally:
            if process and process.poll() is None:
                process.terminate();process.wait(timeout=10)

if __name__=='__main__':main()
