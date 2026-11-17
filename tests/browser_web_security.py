"""Real Chrome probes, synthetic server and no external network."""
import os
import base64
import time
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from security_headers import security_headers
from test_web_security import WebSecurity, minimal_pdf, minimal_jpeg, minimal_webp
from medical_admin.auth import COOKIE
from medical_admin.server import Handler, TARGET_CSP, CURRENT_CSP
from playwright.sync_api import sync_playwright, expect


class WebSecurityBrowser(unittest.TestCase):
    def setUp(self):
        self.csp_mode="enforce" if "pdf_preview" in self._testMethodName else "observe"
        WebSecurity.setUp(self)
    stop = WebSecurity.stop
    new_item = WebSecurity.new_item
    upload = WebSecurity.upload
    tearDown = lambda self: None

    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.browser=cls.pw.chromium.launch(headless=True,
            executable_path=os.environ.get('CHROMIUM_PATH',r'C:\Program Files\Google\Chrome\Application\chrome.exe'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.pw.stop()

    def test_real_chrome_origin_under_both_referrer_policies(self):
        original_allowed=Handler.allowed
        original_header=Handler.send_header
        for policy in ['no-referrer','same-origin']:
            records=[]
            def allowed(handler):
                if handler.command=='POST':
                    records.append((handler.path,handler.headers.get('Origin')))
                return original_allowed(handler)
            def header(handler,key,value):
                return original_header(handler,key,policy if key.lower()=='referrer-policy' else value)
            context=self.browser.new_context()
            try:
                with patch.object(Handler,'allowed',allowed),patch.object(Handler,'send_header',header):
                    page=context.new_page();page.goto(self.base)
                    expect(page.locator('#login-submit')).to_be_visible()
                    page.locator('#password').fill('synthetic-security-password')
                    with page.expect_response(lambda r:'/auth/login' in r.url) as response:
                        page.locator('#login-submit').click()
                    self.assertEqual(response.value.status,403 if policy=='no-referrer' else 303)
                    if policy=='same-origin': expect(page.locator('#nav')).to_be_visible()
                    page.goto(self.base)
                    status=page.evaluate("""async()=>{const s=await(await fetch('/api/auth/status')).json();
                      return (await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json',
                      'X-App-Token':s.token},body:JSON.stringify({password:'synthetic-security-password'})})).status;}""")
                    self.assertEqual(status,200)
                self.assertEqual(records,[('/auth/login','null' if policy=='no-referrer' else self.base),
                    ('/api/auth/login',self.base)])
            finally:context.close()

    def test_handcrafted_image_samples_decode_in_chrome(self):
        context=self.browser.new_context()
        try:
            page=context.new_page()
            for mime,body in [('image/jpeg',minimal_jpeg()),('image/webp',minimal_webp())]:
                with self.subTest(mime=mime):
                    size=page.evaluate("""async data => {const i=new Image();i.src=data;
                        await i.decode();return [i.naturalWidth,i.naturalHeight];}""",
                        'data:'+mime+';base64,'+base64.b64encode(body).decode('ascii'))
                    self.assertEqual(size,[1,1])
        finally:context.close()

    def test_native_pdf_preview_download_and_auth_under_target_csp(self):
        self.new_item();content=minimal_pdf(b' \r\n');file=self.upload('preview.pdf',content)
        evidence=[]
        for mode in ['enforce','observe']:
            self.server.csp_mode=mode
            context=self.browser.new_context(viewport={'width':1100,'height':900})
            try:
                context.add_cookies([{'name':COOKIE,'value':self.session,'url':self.base}])
                page=context.new_page()
                html=page.goto(self.base)
                self.assertEqual(security_headers(html)['content-security-policy'],TARGET_CSP if mode=='enforce' else CURRENT_CSP)
                url=self.base+'/api/office/file?id='+file['id']+'&view=1'
                response=page.goto(url)
                self.assertEqual(response.status,200)
                self.assertEqual(security_headers(response)['content-security-policy'],TARGET_CSP if mode=='enforce' else CURRENT_CSP)
                deadline=time.monotonic()+15
                viewer=None;state={}
                while time.monotonic()<deadline:
                    viewer=next((f for f in page.frames if f.url.startswith('chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/')),None)
                    if viewer:
                        state=viewer.evaluate("() => {const v=document.querySelector('pdf-viewer');return {pages:v?.documentDimensions?.pageDimensions?.length,loaded:v?.initialLoadComplete_};}")
                        if state.get('pages')==1:break
                    page.wait_for_timeout(100)
                self.assertIsNotNone(viewer)
                self.assertEqual(state.get('pages'),1,state)
                expect(viewer.locator('#plugin')).to_be_visible()
                expect(viewer.locator('viewer-toolbar#toolbar')).to_be_visible()
                selector=viewer.locator('viewer-page-selector')
                expect(selector.locator('#pageSelector')).to_have_value('1')
                self.assertEqual(selector.evaluate('(e) => e.shadowRoot.textContent').split(), ['/', '1'])
                proof=Path(__file__).resolve().parents[1]/('tools/.cache/phase0/pdf-'+mode+'.png')
                screenshot=page.screenshot()
                proof.write_bytes(screenshot)
                # Inspect only the known synthetic text area, excluding toolbar/borders.
                pixels=context.new_page()
                dark=pixels.evaluate("""async data => {
                    const image=new Image();image.src='data:image/png;base64,'+data;
                    await image.decode();const c=document.createElement('canvas');
                    c.width=image.width;c.height=image.height;const ctx=c.getContext('2d');
                    ctx.drawImage(image,0,0);const p=ctx.getImageData(400,120,320,40).data;
                    let dark=0;for(let i=0;i<p.length;i+=4)if(p[i]<100&&p[i+1]<100&&p[i+2]<100)dark++;
                    return dark;
                }""",base64.b64encode(screenshot).decode('ascii'))
                pixels.close()
                self.assertGreater(dark,100,'Synthetic PDF body must contain rendered text')
                evidence.append(dict(mode=mode,pages=1,pageSelector='1 / 1',bodyDarkPixels=dark,
                    screenshot=str(proof),sha256=hashlib.sha256(content).hexdigest()))
                download_page=context.new_page()
                download_page.goto(self.base)
                with download_page.expect_download() as download:
                    download_page.evaluate("url => {const a=document.createElement('a');a.href=url;a.download='preview.pdf';document.body.append(a);a.click();}",self.base+'/api/office/file?id='+file['id'])
                destination=Path(self.temp.name)/'native-download.pdf'
                download.value.save_as(destination)
                self.assertEqual(destination.read_bytes(),content)
                self.assertEqual(hashlib.sha256(destination.read_bytes()).hexdigest(),hashlib.sha256(content).hexdigest())
            finally:context.close()
        self.assertEqual(evidence[0]['bodyDarkPixels'],evidence[1]['bodyDarkPixels'])
        (proof.parent/'pdf-evidence.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        auth_evidence=[]
        for mode in ['enforce','observe']:
            self.server.csp_mode=mode
            unauth=self.browser.new_context()
            try:
                page=unauth.new_page();response=page.goto(url)
                self.assertEqual(response.status,401)
                headers=security_headers(response)
                self.assertIn('application/json',headers['content-type'])
                self.assertEqual(headers['content-security-policy'],TARGET_CSP if mode=='enforce' else CURRENT_CSP)
                self.assertFalse(any(f.url.startswith('chrome-extension:') for f in page.frames))
                auth_evidence.append(dict(mode=mode,status=response.status,csp=headers['content-security-policy']))
            finally:unauth.close()
        (proof.parent/'pdf-auth-evidence.json').write_text(json.dumps(auth_evidence,indent=2),encoding='utf-8')

if __name__=='__main__':unittest.main()
