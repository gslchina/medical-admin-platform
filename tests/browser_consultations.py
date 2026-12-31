"""Browser workflows for the consultation handoff, synthetic data and a temporary service only."""
import unittest

from playwright.sync_api import expect
import browser_workflow


class ConsultationBrowser(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save

    def enter(self):
        self.page.locator('#nav a[href="#office"]').click()
        expect(self.page.locator('#office-workspace')).to_be_visible()
        expect(self.page.locator('#office-calendar')).to_be_visible()
        expect(self.page.locator('#office-workspace a[href="#consultations"]')).to_have_count(0)
        self.page.locator('#nav a[href="#consultations"]').click(timeout=1500)
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('会诊管理')
        expect(self.page.locator('#page-title')).to_have_text('会诊管理')
        expect(self.page.locator('#consult-list')).to_be_visible()
        expect(self.page.locator('.top-actions')).not_to_be_visible()

    def button(self, action):
        self.page.locator(f'[data-consult="{action}"]').first.click()

    def field(self, name):
        return self.page.locator(f'#consult-form [name="{name}"]').first

    def submit(self):
        self.page.locator('#consult-form button[type=submit]').click()
        expect(self.page.locator('#consult-confirm')).to_be_visible()
        self.page.locator('#consult-confirm').click()
        expect(self.page.locator('#consult-detail')).to_be_visible()

    def start(self, kind='MDT'):
        self.button('new')
        self.field('kind').select_option(kind)
        self.field('department').select_option(self.a)
        self.field('planned').fill(self.now)
        self.field('location').fill('示例会议室')

    def close(self):
        self.page.locator('#utility .close').click()
        expect(self.page.locator('#utility')).not_to_be_visible()

    def test_mdt_number_lookup_notifications_attendance_and_month(self):
        self.enter()
        self.start()
        self.field('case-number').fill('000012')
        self.button('add-case')
        self.page.locator('[name=case-number]').nth(1).fill('000031')
        self.page.locator('#consult-depts summary').click()
        self.page.locator(f'[name=notified][value="{self.b}"]').check()
        expect(self.page.locator(f'[name=invited][value="{self.b}"]')).to_be_checked()
        self.submit()
        expect(self.page.locator('#consult-detail')).to_contain_text('已通知')
        self.button('edit')
        self.field('status').select_option('已举行')
        self.field('actual').fill(self.now)
        self.field('discussed').check()
        self.page.locator('#consult-depts summary').click()
        self.page.locator(f'[name=attended][value="{self.a}"]').check()
        self.page.locator('#consult-people summary').click()
        self.page.locator(f'[name=people][value="{self.person}"]').check()
        self.submit()
        expect(self.page.locator('#consult-detail')).to_contain_text('已讨论')
        expect(self.page.locator('#consult-detail')).to_contain_text('未讨论')
        self.close()
        self.page.locator('#consult-query').fill('000031')
        expect(self.page.locator('#consult-list tbody tr')).to_have_count(1)
        self.page.locator('#consult-query').fill('不存在')
        expect(self.page.locator('#consult-list')).to_contain_text('没有匹配')
        self.page.locator('[data-consult-metric=cases]').click()
        expect(self.page.locator('#consult-list tbody tr')).to_have_count(1)
        self.button('report')
        expect(self.page.locator('#consult-report')).to_contain_text('讨论 1 例次')
        expect(self.page.locator('#consult-report')).not_to_contain_text('000031')
        with self.page.expect_download() as result:self.button('export')
        text=result.value.path().read_text(encoding='utf-8-sig')
        self.assertIn('例次',text)
        self.assertNotIn('000012',text)
        self.close()
        self.page.reload()
        expect(self.page.locator('#consult-list')).to_contain_text('000012')

    def test_discussion_metric_lists_each_discussed_application_only(self):
        self.enter()
        self.start()
        self.field('status').select_option('已举行')
        self.field('actual').fill(self.now)
        for index,number in enumerate(['0038','0039','0040']):
            if index:self.button('add-case')
            self.page.locator('[name=case-number]').nth(index).fill(number)
            if index!=1:self.page.locator('[name=discussed]').nth(index).check()
        self.submit()
        self.close()
        counter=self.page.locator('[data-consult-metric=cases]')
        expect(counter.locator('strong')).to_have_text('2')
        counter.click()
        rows=self.page.locator('#consult-list tbody tr')
        expect(rows).to_have_count(2)
        expect(rows.nth(0)).to_contain_text('0038')
        expect(rows.nth(1)).to_contain_text('0040')
        expect(self.page.locator('#consult-list')).not_to_contain_text('0039')
        self.page.locator('#consult-query').fill('0040')
        expect(rows).to_have_count(1)
        self.button('detail')
        expect(self.page.locator('#consult-detail')).to_contain_text('0039')
        self.close()
        self.button('reset')
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text('0039')

    def test_delayed_drawer_close_respects_next_keyboard_target(self):
        self.enter()
        self.start()
        self.submit()
        self.close()
        self.button('detail')
        self.page.evaluate("""() => new Promise(resolve=>{
            const dialog=document.querySelector('#utility');
            dialog.addEventListener('close',()=>resolve(true),{once:true});
            dialog.close();
            document.querySelector('[data-consult-metric=cases]').focus();
        })""")
        self.assertTrue(self.page.locator('[data-consult-metric=cases]').evaluate('node=>node===document.activeElement'))
        self.page.keyboard.press('Space')
        expect(self.page.locator('#consult-list tbody tr')).to_have_count(0)
        expect(self.page.locator('#utility')).not_to_be_visible()

    def test_mixed_invitations_and_outgoing_reports(self):
        self.enter()
        self.start()
        self.field('case-number').fill('007')
        for index,hospital in enumerate(['合成东院','合成西院']):
            self.button('add-hospital')
            self.page.locator('[name=hospital]').nth(index).fill(hospital)
        self.submit()
        detail=self.page.locator('#consult-detail')
        expect(detail).to_contain_text('合成西院')
        expect(detail).to_contain_text('邀请证明')
        self.close()
        self.page.locator('#consult-kind').select_option('外请来院')
        expect(self.page.locator('#consult-list tbody tr')).to_have_count(1)
        self.start('本院外出')
        self.field('hospital').fill('合成北院')
        self.field('method').select_option('纸质')
        self.field('approval').select_option('已通过')
        self.field('reference').fill('柜 002')
        self.field('doctor').select_option(self.person)
        self.field('status').select_option('已举行')
        self.field('actual').fill(self.now)
        self.submit()
        expect(detail).to_contain_text('待核返院')
        expect(detail).to_contain_text('柜 002')
        expect(detail).to_contain_text('纸质审批原档')
        self.close()
        self.page.locator('[data-consult-metric=outgoing]').click()
        expect(self.page.locator('#consult-list')).to_contain_text('合成北院')

    def test_preview_escape_and_escaped_values(self):
        self.enter()
        self.start('外请来院')
        self.field('hospital').fill('合成医院<img src=x onerror=alert(1)>')
        self.page.locator('#consult-form button[type=submit]').click()
        expect(self.page.locator('#consult-confirm')).to_be_visible()
        self.field('serial').fill('001')
        expect(self.page.locator('#consult-confirm')).not_to_be_visible()
        self.submit()
        expect(self.page.locator('#consult-detail img')).to_have_count(0)
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#utility')).not_to_be_visible()
        expect(self.page.locator('#consult-list img')).to_have_count(0)
        expect(self.page.locator('#consult-list')).to_contain_text('<img')
        self.page.locator('#nav a[href="#dashboard"]').click()
        expect(self.page.locator('#page-title')).to_have_text('全院总览')

    phrase='synthetic-only-archive-2026'

    def enter_archive(self):
        self.enter()
        self.start('外请来院')
        self.field('hospital').fill('合成转诊医院')
        self.field('method').select_option('钉钉')
        self.field('approval').select_option('已通过')
        self.field('reference').fill('0052')
        self.submit()

    def upload(self,name,raw,slot='邀请证明'):
        self.button('attach')
        form=self.page.locator('#consult-upload')
        form.locator('[name=slot]').select_option(slot)
        form.locator('[name=original]').set_input_files(dict(name=name,mimeType='application/octet-stream',buffer=raw))
        form.locator('[name=password]').fill(self.phrase)
        if form.locator('[name=confirm]').count():form.locator('[name=confirm]').fill(self.phrase)
        form.locator('button[type=submit]').click()
        expect(self.page.locator('#consult-detail')).to_be_visible()

    def unlock(self,password=None):
        form=self.page.locator('#consult-open')
        form.locator('[name=password]').fill(password or self.phrase)
        form.locator('button[type=submit]').click()

    def test_originals_and_missing_materials_across_password_retries(self):
        self.enter_archive()
        raw=b'proof for synthetic invitation 902'
        self.upload('synthetic.txt',raw)
        detail=self.page.locator('#consult-detail')
        expect(detail.locator('.consult-missing')).to_contain_text('钉钉审批原档')
        self.button('preview')
        self.unlock('wrong-synthetic-only-phrase')
        expect(self.page.locator('#consult-error')).to_contain_text('密码')
        expect(self.page.locator('#consult-open input[type=password]')).to_have_value('')
        self.unlock()
        expect(self.page.locator('#consult-preview-file pre')).to_have_text(raw.decode())
        self.assertNotIn(self.phrase,self.page.evaluate('JSON.stringify([localStorage,sessionStorage])'))
        self.button('back')
        expect(detail).to_contain_text('调阅记录')
        self.button('download')
        with self.page.expect_download() as result:self.unlock()
        self.assertEqual(result.value.path().read_bytes(),raw)
        self.assertEqual(result.value.suggested_filename,'synthetic.txt')
        self.button('back')
        self.upload('审批导出件.docx',b'synthetic approval','钉钉审批原档')
        expect(detail.locator('.consult-missing')).to_have_count(0)
        self.close()
        expect(self.page.locator('#consult-list')).to_contain_text('材料已齐')

    def test_pdf_paged_in_drawer_clears_on_session_expiry(self):
        import io
        import pypdfium2 as pdf
        buf=io.BytesIO()
        doc=pdf.PdfDocument.new()
        try:
            for i in (1,2):doc.new_page(200*i,350).close()
            doc.save(buf)
        finally:doc.close()
        self.enter_archive()
        self.upload('模拟邀请函.pdf',buf.getvalue())
        self.button('preview')
        self.unlock()
        area=self.page.locator('#consult-preview-file')
        expect(area.locator('img')).to_be_visible()
        expect(area).to_contain_text('第 1 / 2 页')
        self.page.locator('#consult-next').click()
        expect(area).to_contain_text('第 2 / 2 页')
        self.assertEqual(len(self.context.pages),1)
        self.assertEqual(area.locator('img').evaluate('(e)=>e.naturalWidth'),800)
        with self.server.lock:self.server.auth.sessions.clear()
        self.page.evaluate("()=>fetchSession('status')")
        expect(self.page).to_have_url(self.url+'/locked')
        expect(self.page.locator('#consult-preview-file, #utility')).to_have_count(0)
        expect(self.page.locator('#password')).to_be_visible()
        self.page.go_back()
        expect(self.page.locator('#consult-preview-file img')).to_have_count(0)

    def test_rapid_confirmation_saves_once_and_collision_preserves_local_draft(self):
        from medical_admin.office import Consultations
        self.enter()
        self.start()
        self.field('case-number').fill('0001')
        self.page.locator('#consult-form button[type=submit]').click()
        self.page.locator('#consult-confirm').evaluate('(b)=>{b.click();b.click()}')
        expect(self.page.locator('#consult-detail')).to_be_visible()
        ledger=Consultations(self.store)
        data=ledger.read()
        self.assertEqual(len(data['items']),1)
        self.button('edit')
        self.field('serial').fill('local')
        ledger.change(dict(action='save',id=data['items'][0]['id'],revision=data['revision'],entry=dict(serial='other')))
        self.page.locator('#consult-form button[type=submit]').click()
        self.page.locator('#consult-confirm').click()
        expect(self.page.locator('#consult-error')).to_contain_text('变化')
        expect(self.field('serial')).to_have_value('local')
        self.page.once('dialog',lambda d:d.accept())
        self.button('refresh')
        expect(self.page.locator('#consult-list')).to_contain_text('0001')
        self.assertEqual(ledger.read()['items'][0]['serial'],'other')

    def test_backup_help_mentions_independent_original_password(self):
        self.page.evaluate("location.hash='data/backups'")
        self.page.locator('[data-action=restore]').click()
        expect(self.page.locator('#utility-content')).to_contain_text('原档密码',timeout=1300)

    def test_navigation_and_preview_are_independent_of_earlier_asof(self):
        self.page.locator('#asof').fill(self.old)
        self.page.locator('#asof').dispatch_event('change')
        expect(self.page.locator('#historical')).to_be_visible()
        self.enter()
        self.assertEqual(self.page.locator('#consult-month').input_value(),self.now[:7])
        self.start()
        self.field('case-number').fill('0009')
        self.submit()
        self.close()
        self.page.locator('#nav a[href="#dashboard"]').click()
        expect(self.page.locator('#asof')).to_have_value(self.old)
