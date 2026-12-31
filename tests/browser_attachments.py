from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import browser_office
from playwright.sync_api import expect

class AttachmentBrowser(unittest.TestCase):
 setUpClass=classmethod(browser_office.OfficeBrowser.setUpClass.__func__)
 tearDownClass=classmethod(browser_office.OfficeBrowser.tearDownClass.__func__)
 setUp=browser_office.OfficeBrowser.setUp
 tearDown=browser_office.OfficeBrowser.tearDown
 save=browser_office.OfficeBrowser.save
 seed=browser_office.OfficeBrowser.seed
 def upload(self,name,body):
  self.page.locator('#office-upload-file').set_input_files(dict(name=name,mimeType='text/plain',buffer=body))
  self.page.locator('#office-file-note').fill('合成文件留痕')
  self.page.locator('#office-upload-form button[type=submit]').click()
  expect(self.page.locator('#office-upload-status')).to_contain_text('已归档 1 份附件')
 def test_task_versions_download_delete_and_department_materials(self):
  self.seed();self.page.locator('.office-task').first.locator('summary').click()
  self.page.locator('.office-task[open] [data-office-files]').click();self.upload('上级通知.txt',b'synthetic notice version one')
  self.upload('上级通知.txt',b'synthetic notice version two')
  expect(self.page.locator('.office-file-row')).to_have_count(2)
  with self.page.expect_download() as dl:self.page.locator('.office-file-row a[download]').first.click()
  dest=Path(self.temp.name)/'notice.txt';dl.value.save_as(dest);self.assertIn(dest.read_bytes(),[b'synthetic notice version one',b'synthetic notice version two'])
  self.page.once('dialog',lambda d:d.accept());self.page.locator('[data-office-file-delete]').first.click();expect(self.page.locator('.office-file-row')).to_have_count(1)
  out=Path(__file__).resolve().parents[1]/'docs/reviews/office-attachments-20261116';out.mkdir(parents=True,exist_ok=True)
  self.page.screenshot(path=str(out/'task-files-1440.png'))
  self.page.locator('#utility [data-close]').click()
  expect(self.page.locator('[data-files-department],[data-office-receive]')).to_have_count(0)
  collection=self.page.locator('.office-task').filter(has_text='收集科室工作反馈')
  collection.locator('summary').click()
  collection.locator('[data-office-files]').click()
  expect(self.page.locator('#office-file-received')).to_have_count(0)
  filename='合成历史报送材料.txt'
  self.upload(filename,b'synthetic historical department report')
  with self.store.connect() as connection:
   connection.execute('UPDATE office_files SET department=? WHERE name=?',(self.a,filename))
  self.page.set_viewport_size(dict(width=390,height=900));self.assertTrue(self.page.locator('#utility').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
  self.page.locator('#utility [data-close]').click()
  self.page.reload();expect(self.page.locator('#office-calendar')).to_be_visible()
  collection.locator('summary').click()
  collection.locator('[data-office-files]').click()
  expect(self.page.locator('.office-file-row')).to_have_count(1)
  expect(self.page.locator('.office-file-row')).to_contain_text(filename)
  expect(self.page.locator('#office-file-received')).to_have_count(0)
  self.page.screenshot(path=str(out/'department-files-390.png'))
 def test_failed_file_preserves_earlier_upload_and_backup_download(self):
  self.seed();self.page.locator('.office-task').first.locator('summary').click();self.page.locator('.office-task[open] [data-office-files]').click()
  self.page.locator('#office-upload-file').set_input_files([dict(name='valid.txt',mimeType='text/plain',buffer=b'valid'),dict(name='blocked.html',mimeType='text/html',buffer=b'blocked')])
  self.page.locator('#office-upload-form button[type=submit]').click();expect(self.page.locator('#office-upload-status')).to_contain_text('已归档 1 份；')
  expect(self.page.locator('.office-file-row')).to_have_count(1)
  self.page.once('dialog',lambda d:d.accept());self.page.locator('#utility [data-close]').click()
  expect(self.page.locator('#actions [data-office=backup]')).to_have_count(0)
  self.page.locator('#nav [href="#data"]').click()
  self.page.locator('.data-tabs [data-go="data/backups"]').click()
  download=self.page.get_by_role('button',name='下载完整业务备份',exact=True)
  expect(download).to_be_visible()
  with self.page.expect_download() as dl:download.click()
  self.assertTrue(dl.value.suggested_filename.endswith('.sqlite3'))

if __name__=='__main__':unittest.main(defaultTest='AttachmentBrowser')
