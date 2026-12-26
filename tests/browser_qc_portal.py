"""End-to-end exercise with three distinct browser contexts and a synthetic QC database."""
from pathlib import Path
from io import BytesIO
import argparse
import secrets
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qc_portal import db, server
from qc_portal.__main__ import seed


def exercise(http, password, out, channel):
    faults = []
    url = http.origin
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        def click(p, title):
            p.get_by_role("button",name=title,exact=True).first.click()

        def capture(p, name):
            if out:
                original=p.viewport_size
                height=p.evaluate("Math.max(innerHeight,document.documentElement.scrollHeight)")
                if height>original["height"]:
                    p.set_viewport_size(dict(width=original["width"],height=min(height,4200)))
                p.screenshot(path=str(out/(name+'.png')))
                p.set_viewport_size(original)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), name

        def signin(username):
            p=browser.new_page(viewport={'width':1440,'height':970},locale='zh-CN')
            p.set_default_timeout(5000)
            p.clock.set_fixed_time("2026-12-18T04:00:00Z")
            p.on('pageerror',lambda error:faults.append(str(error)))
            p.on('console',lambda msg:faults.append(msg.text) if 'Content Security Policy' in msg.text else None)
            p.on('dialog',lambda d:d.accept())
            p.on('response', lambda r:print('unexpected',r.url,r.status,flush=True)
                 if r.status>=400 and not r.url.endswith('session') else None)
            p.goto(url)
            p.get_by_placeholder('请输入账号').fill(username)
            p.locator('input[type=password]').fill(password)
            click(p,'登录工作台')
            p.locator('main h1').wait_for()
            return p

        office=signin('office')
        def sizes(p,name):
            for width in [1920,1440,1280,1024,512]:
                p.set_viewport_size(dict(width=width,height=960))
                capture(p,name+'-'+str(width))
            p.set_viewport_size(dict(width=1440,height=970))
            p.evaluate("document.documentElement.style.zoom='200%'")
            capture(p,name+'-css200')
            p.evaluate("document.documentElement.style.zoom=''")
        sizes(office,'home')
        print('Office dashboard OK',flush=True)
        click(office,'派发任务')
        office.get_by_placeholder('名单出处和取数期间').fill('合成在院清单')
        capture(office,'new')
        office.get_by_label('检查表',exact=True).select_option('running')
        office.get_by_placeholder('比例 1–100').fill('100')
        office.locator('textarea').first.fill('QC-TEST001，康复一科，演示事件')
        office.locator('textarea').last.fill('康复一科=qc1')
        click(office,'预览分派')
        office.get_by_text('确认派发',exact=True).wait_for()
        sizes(office,'dispatch')
        click(office,'确认派发')
        office.get_by_text('QC-TEST001',exact=True).wait_for()
        capture(office,'dispatched')
        print('Monthly dispatch OK',flush=True)
        inspector=signin('qc1')
        click(inspector,'QC-TEST001')
        click(inspector,'接收任务')
        status=inspector.locator('.qcf-status')
        expect(status).to_have_count(6)
        for idx in range(6):
            status.nth(idx).select_option('pass' if idx else 'fail')
        inspector.locator('.qcf-note').first.fill('合成检查事实，未见记录')
        capture(inspector,'check')
        click(inspector,'保存草稿')
        inspector.get_by_text('草稿已保存',exact=True).wait_for()
        click(inspector,'提交医务科审阅')
        inspector.locator('main h1, main h2').first.wait_for()
        click(office,'检查台账')
        click(office,'QC-TEST001')
        office.get_by_label('审阅意见或整改要求').fill('请核实并回报落实情况')
        capture(office,'review')
        click(office,'下发康复一科整改')
        office.get_by_text('QC-TEST001',exact=True).wait_for()
        dept=signin('dept')
        expect(dept.get_by_text('康复二科',exact=True)).to_have_count(0)
        click(dept,'QC-TEST001')
        expect(dept.locator('.qcf-note')).to_have_count(0)
        for i,value in enumerate(['原因说明','改进措施','复核证据']):
            dept.locator('textarea').nth(i).fill(value)
        capture(dept,'reply')
        click(dept,'提交整改回报')
        dept.get_by_text('QC-TEST001',exact=True).wait_for()
        click(office,'QC-TEST001')
        office.get_by_placeholder('填写效果核验意见').fill('已核验')
        click(office,'核验通过并销号')
        expect(office.locator('tr').filter(has_text='QC-TEST001')).to_contain_text('已销号')
        print('Three sessions through remediation and verification OK',flush=True)
        # Transfer a different case via xlsx in the same sessions. Replaying the
        # acknowledged file must not submit a second result.
        click(inspector,'我的检查')
        target=inspector.locator('tr').filter(has_text='待接收').filter(has_text='输血病历').first
        target.locator('input[type=checkbox]').check()
        with inspector.expect_download() as book_download:
            click(inspector,'导出派发表')
        with open(book_download.value.path(),'rb') as fp:
            sheet=load_workbook(fp)
        details=sheet['检查结果']
        for n in range(7,details.max_row+1):
            details.cell(n,7).value='符合'
        output=BytesIO()
        sheet.save(output)
        sheet.close()
        def upload():
            with office.expect_file_chooser() as choice:
                click(office,'回收 Excel')
            choice.value.set_files(dict(name="合成回报.xlsx",
                mimeType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",buffer=output.getvalue()))
        upload()
        click(office,'确认送审')
        office.get_by_text('已回收并送审',exact=True).wait_for()
        upload()
        office.get_by_text('内容相同，跳过',exact=True).wait_for()
        expect(office.get_by_role('button',name='确认送审')).to_be_disabled()
        print('Workbook upload, submission and replay OK',flush=True)
        click(office,'工作台')
        with office.expect_download() as download:
            click(office,'导出月报')
        with open(download.value.path(),'rb') as fp:
            book=load_workbook(fp,read_only=True)
            assert len(book.sheetnames)==3
            book.close()
        click(office,'直接抽检')
        office.get_by_label('检查表',exact=True).select_option('archive')
        office.get_by_placeholder('名单出处和取数期间').fill('合成抽检')
        office.locator('textarea').first.fill('QC-ARCHIVE，康复二科，住院01')
        click(office,'预览分派')
        click(office,'开始抽检')
        click(office,'QC-ARCHIVE')
        expect(office.locator('.qcf-item')).to_have_count(80)
        expect(office.locator('.qcf-section[open]')).to_have_count(7)
        office.locator('.qcf-assist summary').click()
        office.get_by_label('简述待核实的问题').fill('输血后缺疗效评价')
        click(office,'查找')
        expect(office.locator('.qcf-match').first).to_contain_text('42')
        click(office,'引用理由到说明')
        expect(office.locator('.qcf-item[data-key="42"] .qcf-status')).to_have_value('')
        assert office.locator('.qcf-item[data-key="42"] .qcf-note').input_value()
        office.locator('.qcf-assist summary').click()
        office.get_by_text('按编号定位 · 80 条',exact=True).click()
        office.locator('.qcf-grid button').filter(has_text='56').click()
        expect(office.locator('.qcf-item[data-key="56"] .qcf-status')).to_be_focused()
        if out:
            office.screenshot(path=str(out/'archive.png'))
        print('XLSX summary and archive direct check OK',flush=True)
        click(office,'工作台')
        click(office,'追加专项')
        office.get_by_label('检查表',exact=True).select_option('blood')
        office.get_by_placeholder('名单出处和取数期间').fill('合成两阶段专项')
        office.locator('textarea').first.fill('QC-RUN，康复一科，记录1，运行\nQC-ARC，康复一科，记录2，终末')
        click(office,'预览分派')
        expect(office.get_by_text('运行 1 条 · 归档 1 条',exact=True)).to_be_visible()
        click(office,'确认派发')
        office.get_by_text('QC-RUN',exact=True).wait_for()
        capture(office,'mixed')
        stage=office.get_by_label('病历阶段',exact=True)
        for selected,active,other in [('运行','QC-RUN','QC-ARC'),('归档','QC-ARC','QC-RUN')]:
            stage.select_option(selected)
            expect(office.get_by_text(active,exact=True)).to_be_visible()
            expect(office.get_by_text(other,exact=True)).to_have_count(0)
        print('Mixed specialty and stage filters OK',flush=True)
        for p in (office,inspector,dept):click(p,'退出')
        assert not faults,faults
        browser.close()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path)
    parser.add_argument('--channel',default='chrome')
    args=parser.parse_args()
    if args.out:
        args.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/db.FILE
        password=secrets.token_urlsafe(18)
        seed(path,password,'2026-12')
        with server.make_server(path) as http:
            thread=threading.Thread(target=http.serve_forever,daemon=True)
            thread.start()
            try:
                exercise(http,password,args.out,args.channel)
            finally:
                http.shutdown()
                thread.join()


if __name__=='__main__':
    main()
