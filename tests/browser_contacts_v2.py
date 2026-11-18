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
