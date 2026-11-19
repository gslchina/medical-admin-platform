import sys,unittest,base64,urllib.error
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_http import HttpWorkflow

class OfficeHttp(unittest.TestCase):
 setUp=HttpWorkflow.setUp
 tearDown=HttpWorkflow.tearDown
 request=HttpWorkflow.request
 def test_office_auth_backup_and_restore(self):
  item=dict(kind='tasks',title='合成办公事项',date='2026-11-16',status='待处理',priority='中')
  self.request('/api/office',dict(action='save',item=item,revision=0))
  saved=self.request('/api/backup',{})['name']
  raw=self.request('/api/backup/download?name='+saved)
  revision=self.request('/api/office')['revision']
  self.request('/api/office',dict(action='save',item=dict(item,title='不在备份中的事项'),revision=revision))
  self.request('/api/restore',dict(file=base64.b64encode(raw).decode()))
  result=self.request('/api/office');self.assertEqual([r['title'] for r in result['items']],['合成办公事项'])
  # A pre-office backup has no office table; restoring it must clear the current ledger.
  from medical_admin.db import Store
  old=Store(Path(self.temp.name)/'old.sqlite3')
  self.request('/api/restore',dict(file=base64.b64encode(old.path.read_bytes()).decode()))
  self.assertEqual(self.request('/api/office')['items'],[])
  self.cookies.clear()
  with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/office')
  self.assertEqual(error.exception.code,401)

if __name__=='__main__':unittest.main(defaultTest='OfficeHttp')
