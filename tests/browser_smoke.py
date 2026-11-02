"""Run against a disposable local server; requires Playwright and Chromium."""
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    proc=subprocess.Popen([sys.executable,'-m','medical_admin.server','--no-browser','--port','18876','--data-dir',directory],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen('http://127.0.0.1:18876/api/health',timeout=.2).close();break
            except Exception:time.sleep(.1)
        with sync_playwright() as p:
            executable=os.environ.get('CHROMIUM_PATH')
            browser=p.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':1440,'height':1050});errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('http://127.0.0.1:18876')
            expect(page.locator('#login-title')).to_have_text('设置管理员密码')
            page.screenshot(path='/tmp/medical-login.png',full_page=True)
            for width,height in [(1366,768),(390,844)]:
                page.set_viewport_size({'width':width,'height':height})
                assert page.evaluate('() => document.documentElement.scrollWidth <= innerWidth')
            page.set_viewport_size({'width':1440,'height':1050})
            page.locator('#password').fill('browser-test-password-2026')
            page.locator('#confirm-password').fill('browser-test-password-2026')
            page.locator('#login-submit').click();page.wait_for_selector('.stats')
            page.locator('#asof').fill('2026-01-01');page.locator('#asof').dispatch_event('change')
            page.wait_for_function("() => document.querySelector('#footer-date').textContent.includes('2026-01-01')")
            def new(k,values):
                page.locator(f'[data-new="{k}"]').first.click()
                for key,value in values.items():
                    field=page.locator(f'#editor [name="{key}"]')
                    if field.evaluate('(e)=>e.tagName')=='SELECT':field.select_option(label=value)
                    else:field.fill(value)
                page.locator('#editor button[type=submit]').click()
                page.wait_for_function("() => !document.querySelector('#editor').open")
            new('departments',dict(name='心内科',locations='1号楼 / 3层',category='临床'))
            page.locator('nav a[href="#departments"]').click();page.get_by_role('button',name='新增科室',exact=False).click()
            page.locator('#editor [name=name]').fill('放射科');page.locator('#editor [name=category]').select_option('医技');page.locator('#editor button[type=submit]').click();page.wait_for_function("() => !document.querySelector('#editor').open")
            page.locator('nav a[href="#people"]').click()
            new('people',dict(employee_no='0001',name='李医生',category='医生',department='心内科',title='主治医师',grade='中级',phone='13800000000'))
            new('people',dict(employee_no='0002',name='王新员工',category='医技',education='硕士研究生',rotation_start='2026-01-01'))
            page.locator('nav a[href="#rotations"]').click()
            new('rotations',dict(person='0002 · 王新员工',department='心内科',start='2026-01-01',end='2026-03-31'))
            new('rotations',dict(person='0002 · 王新员工',department='放射科',start='2026-04-01',end='2026-06-30'))
            page.locator('nav a[href="#beds"]').click();page.locator('[data-tab=wards]').click()
            new('wards',dict(name='一病区',building='1号楼',floor='3层'))
            page.locator('[data-tab=beds]').click();page.locator('[data-action=generate-beds]').click()
            page.locator('#bed-count').fill('3');page.locator('#bed-ward').select_option(label='一病区');page.locator('#bed-dept').select_option(label='心内科');page.locator('#bed-generate').click();page.wait_for_function("() => !document.querySelector('#utility').open")
            expect(page.locator('#row-count')).to_have_text('3 条记录')
            page.locator('nav a[href="#contacts"]').click();expect(page.locator('#list-table')).to_contain_text('13800000000')
            with page.expect_download() as dl:page.locator('[data-action=export]').click()
            downloaded=Path(directory)/'contacts.xlsx';dl.value.save_as(downloaded)
            from openpyxl import load_workbook
            wb=load_workbook(downloaded);assert wb.active.max_row==2;wb.close()
            page.locator('nav a[href="#dashboard"]').click();page.wait_for_selector('.stats')
            expect(page.locator('.stat strong').nth(0)).to_have_text('2 人')
            page.locator('#toast').evaluate("e=>e.classList.add('hidden')")
            page.screenshot(path='/tmp/medical-dashboard-populated.png',full_page=True)
            for width,height in [(1366,768),(1920,1080),(390,844)]:
                page.set_viewport_size({'width':width,'height':height})
                page.screenshot(path=f'/tmp/medical-layout-{width}.png',full_page=True)
                dimensions=page.evaluate('() => ({width:innerWidth, document:document.documentElement.scrollWidth})')
                assert dimensions['document']<=dimensions['width'],dimensions
            page.set_viewport_size({'width':1440,'height':1050})
            page.locator('#asof').fill('2026-04-01');page.locator('#asof').dispatch_event('change')
            page.wait_for_function("() => document.querySelector('#footer-date').textContent.includes('2026-04-01')")
            page.locator('nav a[href="#people"]').click()
            row=page.locator('tbody tr').filter(has_text='王新员工');assert '放射科' in row.inner_text();assert '轮转' in row.inner_text()
            # Editing a linked record opens its full data and preserves zero-prefixed ID.
            page.locator('tbody tr').filter(has_text='李医生').locator('[data-edit]').click()
            assert page.locator('#editor [name=employee_no]').input_value()=='0001'
            page.locator('#editor [name=phone]').fill('13900000000');page.locator('#editor button[type=submit]').click();page.wait_for_function("() => !document.querySelector('#editor').open")
            page.locator('nav a[href="#contacts"]').click();expect(page.locator('#list-table')).to_contain_text('13900000000')
            # History date restores earlier contact data in this implementation.
            page.locator('#asof').fill('2026-01-01');page.locator('#asof').dispatch_event('change')
            page.wait_for_function("() => document.querySelector('#list-table').textContent.includes('13800000000')")
            page.locator('nav a[href="#people"]').click()
            page.locator('tbody tr').filter(has_text='王新员工').get_by_role('button',name='详情',exact=True).click()
            expect(page.locator('#detail-content')).to_contain_text('轮转计划')
            page.locator('#detail [data-edit="people"]').click()
            page.locator('#editor [name=notes]').fill('详情页联动验证')
            page.locator('#editor button[type=submit]').click()
            expect(page.locator('#editor')).not_to_be_visible()
            expect(page.locator('#detail-content .details')).to_contain_text('详情页联动验证')
            page.locator('#detail [data-close]').click()
            page.locator('nav a[href="#beds"]').click()
            page.locator('tbody tr').filter(has_text='001').locator('input[type=checkbox]').check()
            page.locator('[data-action=bulk]').click()
            page.locator('#bulk-dept').select_option(label='放射科')
            page.locator('#bulk-date').fill('2026-02-01')
            page.once('dialog',lambda dialog:dialog.accept())
            page.locator('#bulk-save').click()
            expect(page.locator('#utility')).not_to_be_visible()
            page.locator('#asof').fill('2026-02-01');page.locator('#asof').dispatch_event('change')
            expect(page.locator('tbody tr').filter(has_text='001')).to_contain_text('放射科')
            page.locator('#asof').fill('2026-01-01');page.locator('#asof').dispatch_event('change')
            expect(page.locator('tbody tr').filter(has_text='001')).to_contain_text('心内科')
            # Backups and import previews are exercised through real HTTP in the browser context.
            result=page.evaluate("""async()=>{const b=await(await fetch('/api/bootstrap')).json();return await(await fetch('/api/backup',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':b.token},body:'{}'})).json()}""")
            assert result['name'].endswith('.sqlite3')
            # A fresh browser context cannot read or modify business data.
            stranger=browser.new_context()
            locked=stranger.new_page();locked.goto('http://127.0.0.1:18876')
            expect(locked.locator('#login-title')).to_have_text('欢迎回来')
            assert locked.request.get('http://127.0.0.1:18876/api/state').status==401
            assert locked.request.post('http://127.0.0.1:18876/api/save',data={'changes':[]}).status==401
            stranger.close()
            page.locator('#change-password').click()
            page.locator('#old-password').fill('browser-test-password-2026')
            page.locator('#new-password').fill('updated-browser-password-2026')
            page.locator('#repeat-password').fill('updated-browser-password-2026')
            with page.expect_navigation():page.locator('#password-form button[type=submit]').click()
            page.wait_for_selector('#nav a')
            page.locator('#logout').click()
            expect(page.locator('#login-title')).to_have_text('欢迎回来')
            page.locator('#password').fill('wrong-password');page.locator('#login-submit').click()
            expect(page.locator('#login-error')).to_contain_text('密码不正确')
            page.locator('#password').fill('updated-browser-password-2026');page.locator('#login-submit').click()
            page.wait_for_selector('.stats')
            expect(page.locator('.stat strong').nth(0)).to_have_text('2 人')
            assert not errors,errors
            browser.close()
            print('Browser smoke passed: manual create, linked contacts, rotation dates, beds, Excel download, history, backup; no JS errors.')
    finally:
        proc.terminate();proc.wait(timeout=10)
