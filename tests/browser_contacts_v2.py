"""Phase 2 contacts: synthetic data, native drawers and bounded text rendering."""
import unittest
import browser_workflow as bw
from playwright.sync_api import expect

class ContactsV2(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save
    submit = bw.WorkflowBrowser.submit


    def test_visual_polish_edges_headers_copy_hint_and_radius(self):
        identity=self.save('contacts',dict(name='合成对齐联系人',kind='公用',department=self.a,phone='0012345678',status='启用'),self.old)
        self.page.goto(self.url+'/#contacts');self.page.reload()
        row=self.page.locator(f'[data-contact-row="{identity}"]')
        expect(row).to_be_visible()
        for width in (1920,1024):
            with self.subTest(width=width):
                self.page.set_viewport_size(dict(width=width,height=1080))
                edges=self.page.evaluate("""()=>{const x=s=>document.querySelector(s).getBoundingClientRect().x;
                    const inset=s=>{const e=document.querySelector(s);return e.getBoundingClientRect().x+parseFloat(getComputedStyle(e).paddingLeft)};
                    return {title:x('#page-title'),content:x('#content'),main:inset('#main-content')};}""")
                self.assertAlmostEqual(edges['title'],edges['content'],delta=1)
                self.assertAlmostEqual(edges['title'],edges['main'],delta=1)
                expect(self.page.locator('#breadcrumb')).not_to_be_visible()
                expect(self.page.locator('.workspace > footer')).to_have_count(0)
        with self.subTest(part='headers'):
            expect(self.page.locator('#list-table th').nth(0)).to_have_text('名称／联系人／类型')
            expect(self.page.locator('#list-table th').nth(2)).to_have_text('主号／分机')
        phone=row.locator('.phone').first
        expect(phone).to_have_attribute('aria-label','复制主号 0012345678')
        for action in ('hover','focus'):
            with self.subTest(part='copy-hint',action=action):
                getattr(phone,action)()
                self.assertEqual(phone.evaluate("e=>getComputedStyle(e,'::after').content"),'"点击复制"')
                self.assertEqual(phone.evaluate("e=>getComputedStyle(e,'::after').visibility"),'visible')
        row.locator('.contact-name').click()
        expect(self.page.locator('#detail')).to_be_visible()
        self.assertEqual(self.page.locator('#detail').evaluate('e=>getComputedStyle(e).borderTopLeftRadius'),'16px')

    def test_ledger_drawer_geometry_focus_and_dirty_cancel(self):
        identity=self.save('contacts',dict(name='合成药房',kind='公用',department=self.a,phone='0012345678',short_phone='0012',extra='夜间 0099',status='启用',notes='合成资料'),self.old)
        self.page.goto(self.url+'/#contacts');self.page.reload()
        for width in (1920,1440,1280,1024):
            with self.subTest(width=width):
                self.page.set_viewport_size(dict(width=width,height=900))
                # Three category chips plus an explicit All reset.
                expect(self.page.locator('[data-contact-kind]')).to_have_count(4)
                row=self.page.locator(f'tr[data-contact-row="{identity}"]')
                button=row.locator('.row-actions button').last
                box=button.bounding_box()
                self.assertLessEqual(box['x']+box['width'],width)
                self.assertTrue(button.evaluate('''e=>{const r=e.getBoundingClientRect();const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return hit===e||e.contains(hit)}'''))
                row.click(position=dict(x=5,y=5))
                drawer=self.page.locator('dialog[open].entity-drawer')
                expect(drawer).to_have_count(1)
                box=drawer.bounding_box();self.assertAlmostEqual(box['width'],480,delta=1)
                self.assertAlmostEqual(box['x']+box['width'],width,delta=1)
                self.assertAlmostEqual(drawer.locator('.dialog-head').bounding_box()['height'],64,delta=1)
                drawer.locator('[data-edit=contacts]').click()
                expect(self.page.locator('dialog[open].entity-drawer')).to_have_count(1)
                drawer.locator('[name=notes]').fill('未保存')
                for accept in (False,True):
                    seen=[]
                    def confirm(d):
                        seen.append(d.type)
                        d.accept() if accept else d.dismiss()
                    self.page.on('dialog',confirm)
                    try:self.page.keyboard.press('Escape')
                    finally:self.page.remove_listener('dialog',confirm)
                    self.assertEqual(seen,['confirm'])
                    expect(drawer).to_have_count(0 if accept else 1)
                self.assertEqual(self.page.evaluate('document.activeElement.dataset.contactRow'),identity)
                self.assertEqual(self.store.current(self.now)['contacts'][identity]['notes'],'合成资料')

    def test_primary_token_and_styleguide(self):
        self.assertEqual(self.page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--color-primary').trim().toLowerCase()"),'#1d4ed8')
        expect(self.page.locator('#nav a[href*=styleguide]')).to_have_count(0)
        response=self.page.goto(self.url+'/styleguide.html')
        self.assertEqual(response.status,200)
        expect(self.page.locator('h1')).to_have_text('组件样张')
        self.page.locator('[data-sample-drawer]').click()
        expect(self.page.locator('dialog[open]')).to_be_visible()
        self.page.keyboard.press('Escape')
        expect(self.page.locator('dialog[open]')).to_have_count(0)

    def test_maximum_text_positions_and_over_limit_unchanged(self):
        variants={'unbroken':'A','newlines':'行\n','html':'<img src=x onerror="window.__xss=1">&\'','rtl_combining':'אבe\u0301'}
        for variant,unit in variants.items():
            for field in ('name','notes'):
                with self.subTest(variant=variant,field=field):
                    marker='LONG'+variant+field
                    value=marker+(unit*10000)[:10000-len(marker)-1]+'Z'
                    self.assertEqual(len(value),10000)
                    data=dict(name=marker,kind='公用',department=self.a,phone='00123',status='启用',notes='')
                    data[field]=value
                    identity=self.save('contacts',data,self.old)
                    self.page.goto(self.url+'/#contacts');self.page.reload()
                    self.page.locator('#search').fill(marker)
                    row=self.page.locator(f'tr[data-contact-row="{identity}"]')
                    node=row.locator('.contact-name' if field=='name' else '.contact-notes')
                    self.assertEqual(node.text_content(),value)
                    self.assertTrue(node.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
                    row.locator('.row-actions [data-detail]').click()
                    detail=self.page.locator('#detail-content .details dd').filter(has_text=value)
                    self.assertEqual(detail.count(),1)
                    self.assertEqual(detail.text_content(),value)
                    self.assertTrue(detail.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
                    self.page.keyboard.press('Escape')
                    self.page.goto(self.url+'/#overview')
                    self.page.locator('#global-search').fill(marker)
                    result=self.page.locator('.search-result').filter(has=self.page.locator(f'[data-detail="contacts"][data-id="{identity}"]'))
                    if field=='notes':
                        self.assertEqual(result.locator('summary').count(),1,'full notes disclosure not implemented')
                        result.locator('summary').click()
                        shown=result.locator('.contact-search-notes')
                    else: shown=result.locator('[data-detail="contacts"]')
                    self.assertEqual(shown.text_content(),value)
                    self.assertTrue(shown.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
                    self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                    self.assertIsNone(self.page.evaluate('window.__xss'))
                    before=self.store.current(self.now)
                    history=self.store.history('contacts',identity)
                    oversized=dict(data);oversized[field]=value+'X'
                    response=self.page.request.post(self.url+'/api/save',data={'changes':[dict(entity='contacts',id=identity,data=oversized,effective=self.now)]},headers={'Origin':self.url,'X-App-Token':self.page.request.get(self.url+'/api/bootstrap').json()['token']})
                    self.assertEqual(response.status,400)
                    self.assertEqual(self.store.current(self.now),before)
                    self.assertEqual(self.store.history('contacts',identity),history)

    def test_future_contact_editor_has_terminal_state_and_deadline(self):
        from datetime import timedelta
        future=(bw.date.today()+timedelta(days=10)).isoformat()
        identity=self.save('contacts',dict(name='合成未来联系人',kind='公用',status='启用',phone='00123'),future)
        self.page.goto(self.url+'/#contacts');self.page.reload()
        self.assertEqual(self.page.locator(f'[data-contact-row="{identity}"]').count(),0)
        bw.WorkflowBrowser.asof(self,future)
        self.page.locator(f'[data-contact-row="{identity}"] .contact-name').click()
        self.page.locator('#detail [data-edit=contacts]').click()
        expect(self.page.locator('#editor')).to_be_visible()
        expect(self.page.locator('#form-error')).to_have_text('该日期尚无此记录，请核对生效日期。')
        self.assertNotIn('读取',self.page.locator('#edit-title').inner_text())
        self.assertNotEqual(self.page.locator('#editor').get_attribute('aria-busy'),'true')
        self.assertEqual(self.store.history('contacts',identity)[0]['effective'],future)
        self.page.keyboard.press('Escape')
        # A hung baseline request must end visibly within five seconds.
        pending=[]
        self.page.route('**/api/state?*',lambda route:pending.append(route))
        self.page.locator('[data-new=contacts]').first.click()
        expect(self.page.locator('#form-error')).to_contain_text('超时',timeout=5000)
        retry=self.page.locator('#form-fields button')
        expect(retry).to_have_text('重试')
        self.assertNotEqual(self.page.locator('#editor').get_attribute('aria-busy'),'true')
        for route in pending: route.abort()
        self.page.unroute('**/api/state?*')
        retry.click()
        expect(self.page.locator('#editor [name=name]')).to_be_visible()

    def test_contact_history_error_retry_and_empty_states(self):
        import json
        identity=self.save('contacts',dict(name='合成历史联系人',kind='公用',status='启用',phone='0099',notes='其他内容保留'),self.old)
        history=self.store.history('contacts',identity)
        for failure in ('http500','network','empty'):
            with self.subTest(failure=failure):
                self.page.goto(self.url+'/#contacts');self.page.reload()
                requests=[];pending=[]
                def intercept(route):
                    requests.append(route.request.url)
                    if len(requests)>1:
                        pending.append(route);return
                    if failure=='network': route.abort('failed')
                    else: route.fulfill(status=500 if failure=='http500' else 200,content_type='application/json',body=json.dumps({'error':'合成历史错误'} if failure=='http500' else []))
                self.page.route('**/api/history?*',intercept)
                try:
                    self.page.locator(f'[data-contact-row="{identity}"] .contact-name').click()
                    region=self.page.locator('#record-history')
                    if failure=='empty':
                        expect(region).to_have_text('暂无历史记录')
                    else:
                        expect(region).to_contain_text('读取历史失败')
                        retry=region.get_by_role('button',name='重试')
                        expect(retry).to_be_visible()
                        retry.click()
                        expect(retry).to_be_disabled()
                        retry.evaluate('(b)=>{b.click();b.click()}')
                        self.assertEqual(len(requests),2)
                        self.assertEqual(len(pending),1)
                        pending.pop().fulfill(status=200,content_type='application/json',body=json.dumps(history))
                        expect(region.locator('.history-item')).to_have_count(len(history))
                    expect(self.page.locator('#detail')).to_be_visible()
                    expect(self.page.locator('#detail-content .details')).to_contain_text('其他内容保留')
                finally:
                    for route in pending: route.abort()
                    self.page.unroute('**/api/history?*',intercept)
                    if self.page.locator('#detail').is_visible(): self.page.keyboard.press('Escape')

    def test_contact_focus_after_save_refresh_and_filtered_creation(self):
        for creating,excluded in ((False,False),(False,True),(True,False),(True,True)):
            with self.subTest(creating=creating,excluded=excluded):
                marker='FOCUS'+str(creating)+str(excluded)
                identity=None
                if not creating:
                    identity=self.save('contacts',dict(name=marker,kind='公用',status='启用',phone='00123'),self.old)
                self.page.goto(self.url+'/#contacts');self.page.reload()
                self.page.locator('#search').fill(marker)
                if creating:
                    self.page.locator('#actions [data-new=contacts]').click()
                else:
                    row=self.page.locator(f'[data-contact-row="{identity}"]')
                    row.focus();self.page.keyboard.press('Enter')
                    self.page.locator('#detail [data-edit=contacts]').click()
                name=('排除'+marker[::-1]) if excluded else marker
                self.page.locator('#editor [name=name]').fill(name)
                self.page.locator('#editor [name=phone]').fill('00789')
                self.submit()
                expect(self.page.locator('#toast')).to_contain_text('已保存')
                if creating:
                    identity=next(i for i,r in self.store.current(self.now)['contacts'].items() if r['name']==name)
                if excluded:
                    expect(self.page.locator('#actions [data-new=contacts]' if creating else '#search')).to_be_focused()
                else:
                    expect(self.page.locator(f'[data-contact-row="{identity}"]')).to_be_focused()

    def test_contact_focus_cancel_and_failed_save(self):
        identity=self.save('contacts',dict(name='合成焦点失败',kind='公用',status='启用',phone='00123'),self.old)
        self.page.goto(self.url+'/#contacts');self.page.reload()
        row=self.page.locator(f'[data-contact-row="{identity}"]')
        row.focus();self.page.keyboard.press('Enter')
        self.page.keyboard.press('Escape');expect(row).to_be_focused()
        row.focus();self.page.keyboard.press('Enter')
        self.page.locator('#detail [data-edit=contacts]').click()
        self.page.keyboard.press('Escape');expect(row).to_be_focused()
        row.focus();self.page.keyboard.press('Enter')
        self.page.locator('#detail [data-edit=contacts]').click()
        self.page.locator('#editor [name=phone]').fill('00999')
        history=self.store.history('contacts',identity)
        def reject(route):
            if route.request.post_data_json.get('preview'):route.continue_()
            else:route.fulfill(status=500,content_type='application/json',body='{"error":"合成保存失败"}')
        self.page.route('**/api/save',reject)
        try:
            self.page.locator('#editor button[type=submit]').click()
            expect(self.page.locator('#edit-confirm')).to_be_visible()
            self.page.locator('#edit-confirm-save').click()
            expect(self.page.locator('#form-error')).to_have_text('合成保存失败')
            expect(self.page.locator('#editor')).to_be_visible()
            self.assertEqual(self.store.history('contacts',identity),history)
            seen=[]
            def discard(d):seen.append(d.type);d.accept()
            self.page.on('dialog',discard)
            try:self.page.keyboard.press('Escape')
            finally:self.page.remove_listener('dialog',discard)
            self.assertEqual(seen,['confirm'])
            expect(row).to_be_focused()
        finally:self.page.unroute('**/api/save',reject)
