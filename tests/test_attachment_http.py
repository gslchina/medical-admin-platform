import base64,unittest,urllib.error
from pathlib import Path
import test_http
from medical_admin.office import Office

class AttachmentHttp(unittest.TestCase):
 setUp=test_http.HttpWorkflow.setUp
 tearDown=test_http.HttpWorkflow.tearDown
 request=test_http.HttpWorkflow.request
 def test_authenticated_download_and_complete_restore(self):
  row=self.request('/api/office',dict(action='save',revision=0,item=dict(kind='tasks',title='合成通知',date='2026-11-16',status='待处理',priority='中')))['items'][0]
  result=self.request('/api/office',dict(action='upload',revision=1,id=row['id'],name='通知.pdf',file=base64.b64encode(b'%PDF-1.4 synthetic').decode()))
  file_id=result['files'][0]['id']
  self.assertEqual(self.request('/api/office/file?id='+file_id),b'%PDF-1.4 synthetic')
  saved=self.request('/api/backup',{})['name'];raw=self.request('/api/backup/download?name='+saved)
  self.request('/api/office',dict(action='file-delete',revision=2,file_id=file_id))
  self.request('/api/restore',dict(file=base64.b64encode(raw).decode()))
  self.assertEqual(self.request('/api/office/file?id='+file_id),b'%PDF-1.4 synthetic')
  self.cookies.clear()
  with self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/office/file?id='+file_id)
  self.assertEqual(error.exception.code,401)

 def test_streaming_restore_beyond_previous_180mb_limit(self):
  import http.client,json
  from medical_admin.db import Store
  candidate=Store(self.store.backup(self.temp.name))
  with candidate.connect() as c:
   c.execute('CREATE TABLE backup_padding(data BLOB)')
   c.execute('INSERT INTO backup_padding VALUES(zeroblob(?))',(181*1024*1024,))
  self.assertGreater(candidate.path.stat().st_size,180*1024*1024)
  connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=60)
  connection.putrequest('POST','/api/restore')
  connection.putheader('Content-Type','application/octet-stream')
  connection.putheader('X-App-Token',self.server.token)
  connection.putheader('Cookie','; '.join(c.name+'='+c.value for c in self.cookies))
  connection.putheader('Content-Length',str(candidate.path.stat().st_size));connection.endheaders()
  with candidate.path.open('rb') as data:
   while chunk:=data.read(1024*1024):connection.send(chunk)
  response=connection.getresponse();result=json.loads(response.read());connection.close()
  self.assertEqual(response.status,200,result);self.assertTrue(result['reload'])
  self.assertEqual(list(Path(self.temp.name).glob('restore-*.sqlite3')),[])

if __name__=='__main__':unittest.main()
