"""Launch the real single-user workbench with short-lived, synthetic fixtures."""
import argparse
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from medical_admin import server
from medical_admin.db import Store
from medical_admin.quality import Quality


def seed(store):
    today = store.local_now().date()
    names = ['康复一科', '康复二科']
    departments = store.apply([
        dict(entity='departments', effective=today.isoformat(),
             data=dict(name=name, category='临床', status='启用')) for name in names
    ])['ids']
    store.apply([
        dict(entity='people', effective=today.isoformat(),
             data=dict(name='合成质控员' + suffix, employee_no=f'{index:04d}', category='医生',
                       status='在职', department=department, grade='中级', qc_role='科室质控员'))
        for index, (department, suffix) in enumerate(zip(departments, '甲乙'), 1)
    ])
    service = Quality(store)
    direct = dict(month=today.isoformat()[:7], mode='direct', kind='running',
                  source='合成试用清单', title='试用 · 运行病历直抽',
                  due=(today + timedelta(days=3)).isoformat(),
                  rows=[dict(ref=f'QC-{i:03d}', dept=name) for i, name in enumerate(names, 1)])
    preview = service.change(dict(direct, action='preview'))
    service.change(dict(direct, action='publish', seed=preview['settings']['seed'],
                        fingerprint=preview['fingerprint'], workRevision=preview['workRevision']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    # Cookies are scoped to a host, not a port. Keep this process's login separate.
    server.COOKIE = 'medical_quality_trial_session'
    with tempfile.TemporaryDirectory(prefix='medical-quality-trial-') as temp:
        store = Store(Path(temp) / 'synthetic.sqlite3')
        seed(store)
        with server.Server(('127.0.0.1', 0), store) as app:
            url = f'http://127.0.0.1:{app.server_port}/'
            print('医务工作台 · 合成试用　' + url, flush=True)
            print('请设置临时密码，勿填真实资料。进入全院总览 → 病历质控 → 医务科待办。', flush=True)
            print('管理员菜单退出程序或在这里按 Ctrl+C。正常退出时清理试用库，下载文件自行保留。', flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            try:
                app.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
