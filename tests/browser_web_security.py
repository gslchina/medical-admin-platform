"""Real Chrome probes, synthetic server and no external network."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_web_security import WebSecurity
from medical_admin.server import Handler
from playwright.sync_api import sync_playwright, expect


class WebSecurityBrowser(unittest.TestCase):
    setUp = WebSecurity.setUp
    stop = WebSecurity.stop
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


if __name__=='__main__':unittest.main()
