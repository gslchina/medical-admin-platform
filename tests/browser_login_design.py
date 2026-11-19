import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import browser_workflow
from medical_admin.auth import Auth
from playwright.sync_api import expect

class LoginDesign(unittest.TestCase):
 setUpClass=classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
 tearDownClass=classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
 setUp=browser_workflow.WorkflowBrowser.setUp
 tearDown=browser_workflow.WorkflowBrowser.tearDown
 save=browser_workflow.WorkflowBrowser.save
 def fresh(self):
  context=self.browser.new_context(viewport=dict(width=1440,height=1000));self.addCleanup(context.close)
  p=context.new_page();p.goto(self.url);expect(p.locator('#login-form')).to_be_visible();return p
 def test_responsive_visuals_and_reduced_motion(self):
  p=self.fresh();out=Path(__file__).resolve().parents[1]/'docs/reviews/login-hero-20261116';out.mkdir(parents=True,exist_ok=True)
  for width in [1920,1440,1024,768,390]:
   p.set_viewport_size(dict(width=width,height=1000 if width>390 else 844));self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=innerWidth'))
   p.locator('#password').blur();p.mouse.move(0,0)
   p.screenshot(path=str(out/f'login-{width}.png'),full_page=True,animations='disabled')
   self.assertEqual(p.locator('.login-intro').is_visible(),width>=1024)
  self.assertEqual(p.locator('img').count(),1)
  expect(p.locator('.login-hero')).to_have_attribute('src','/images/login-hero.png')
  self.assertTrue(p.locator('.login-hero').evaluate('(e)=>e.complete&&e.naturalWidth>0'))
  p.emulate_media(reduced_motion='reduce');self.assertEqual(p.locator('#password-wrap').evaluate('(e)=>getComputedStyle(e).animationName'),'none')
 def test_show_password_wrong_password_and_enter(self):
  p=self.fresh();expect(p.locator('#password')).to_have_attribute('data-1p-ignore','true');expect(p.locator('#confirm-password')).to_have_attribute('data-1p-ignore','true')
  p.locator('#password').fill('incorrect-password')
  p.locator('[data-password-toggle=password]').click();expect(p.locator('#password')).to_have_attribute('type','text')
  p.locator('[data-password-toggle=password]').click();expect(p.locator('#password')).to_have_attribute('type','password')
  p.locator('#password').press('Enter');expect(p.locator('#login-error')).to_contain_text('密码不正确')
  expect(p.locator('#password')).to_have_attribute('aria-invalid','true')
  p.locator('#password').fill('workflow-test-password');p.locator('#password').press('Enter');expect(p.locator('#nav')).to_be_visible()
 def test_first_setup_mismatch_and_confirm_visibility(self):
  folder=Path(self.temp.name)/'new-login-auth';folder.mkdir();self.server.auth=Auth(folder);p=self.fresh()
  expect(p.locator('#confirm-field')).to_be_visible();p.locator('#password').fill('new-password-2026');p.locator('#confirm-password').fill('different-password')
  p.locator('#login-submit').click();expect(p.locator('#login-error')).to_contain_text('两次输入的密码不一致')
  p.locator('#confirm-password').fill('new-password-2026');p.locator('[data-password-toggle=confirm-password]').click();expect(p.locator('#confirm-password')).to_have_attribute('type','text')
  p.locator('#login-submit').click();expect(p.locator('#nav')).to_be_visible()

if __name__=='__main__':unittest.main(defaultTest='LoginDesign')
