"""Measure the real app against disposable synthetic data; never opens user data."""
import argparse
import json
import statistics
import sys
import tempfile
import threading
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from medical_admin.db import Store
from medical_admin.server import Server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright, expect
    at = date.today().isoformat()
    report = {'scope': 'temporary synthetic database, macOS Chrome', 'date': at}
    with tempfile.TemporaryDirectory(prefix='medical-benchmark-') as folder:
        store = Store(Path(folder)/'medical.sqlite3')

        def batch(kind, rows, effective='2025-01-01'):
            return store.apply([dict(entity=kind, data=row, effective=effective) for row in rows])['ids']

        departments = batch('departments', [dict(name=f'虚拟科室{i:02}', category='临床', status='启用') for i in range(20)])
        wards = batch('wards', [dict(name=f'虚拟病区{i:02}', building='虚拟楼', floor=str(i+1), count_mode='床位明细', status='启用') for i in range(10)])
        people = [dict(employee_no=f'{i:05}', name=f'虚拟医生{i:05}', category='医生', department=departments[i%20], position='无', status='在职', phone=f'虚拟号码{i:05}', grade='中级') for i in range(1000)]
        ids = batch('people', people)
        batch('beds', [dict(number=f'B{i:05}', ward=wards[i%10], department=departments[i%20], room=f'{i//10:03}') for i in range(3000)])
        # Twelve effective boundaries, each with 100 real historical changes.
        for month in range(1, 13):
            store.apply([dict(entity='people', id=ids[i], effective=f'2025-{month:02}-15', data=dict(people[i], notes=f'虚拟历史版本{month}')) for i in range(100)])
        timings = []
        for _ in range(5):
            start = time.perf_counter(); view = store.view(at)
            timings.append(round((time.perf_counter()-start)*1000, 2))
        assert len(view['data']['people']) == 1000 and len(view['data']['beds']) == 3000
        with store.connect() as connection:
            versions = connection.execute('SELECT COUNT(*) FROM versions').fetchone()[0]
        report.update(people=1000, beds=3000, versions=versions, state_ms=timings, state_median_ms=statistics.median(timings))
        server = Server(('127.0.0.1', 0), store)
        server.auth.setup('benchmark-temporary-password')
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless=True)
                try:
                    page = browser.new_page(viewport={'width':1440, 'height':1000}); errors=[]
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    start=time.perf_counter(); page.goto(f'http://127.0.0.1:{server.server_port}')
                    page.locator('#password').fill('benchmark-temporary-password'); page.locator('#login-submit').click(); page.wait_for_selector('#global-search')
                    report['login_to_dashboard_ms']=round((time.perf_counter()-start)*1000, 2)
                    report['lists']=[]
                    for route, target, count in [('data/people','虚拟医生00999',1000),('beds/beds','B02999',3000),('contacts','虚拟医生00999',1000)]:
                        start=time.perf_counter();page.evaluate('(r)=>location.hash=r',route)
                        expect(page.locator('tbody tr')).to_have_count(count)
                        rendered=round((time.perf_counter()-start)*1000,2)
                        elapsed=page.evaluate('''async text => {const e=document.querySelector('#search'),t=performance.now();e.value=text;e.dispatchEvent(new Event('input',{bubbles:true}));await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame);return performance.now()-t;}''',target)
                        expect(page.locator('tbody tr')).to_have_count(1)
                        report['lists'].append(dict(route=route,initial_rows=count,render_ms=rendered,filter_to_paint_ms=round(elapsed,2)))
                    report['page_errors']=errors
                    assert not errors
                finally: browser.close()
        finally:
            server.shutdown();server.server_close();thread.join()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))


if __name__ == '__main__':
    main()
