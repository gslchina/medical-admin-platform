import base64,json,tempfile,unittest
from pathlib import Path
from medical_admin.db import Store,ValidationError,Conflict
from medical_admin.office import Office
from medical_admin.attachments import Attachments

class AttachmentTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.store=Store(Path(self.temp.name)/'db.sqlite3');self.office=Office(self.store)
  self.dep=self.store.apply([dict(entity='departments',effective='2026-01-01',data=dict(name='合成科室',category='临床',status='启用'))])['ids'][0]
  legacy=dict(id='LEGACY',kind='collections',title='合成催收',date='2026-11-16',status='进行中',priority='中',targets=[self.dep])
  self.row=self.office.change(dict(action='import',revision=1,backup=dict(version=1,items=[legacy])))['items'][0]
 def upload(self,**extra):
  body=dict(action='upload',id=self.row['id'],revision=self.office.read()['revision'],name='合成附件.txt',reported='2026-11-16',note='初稿',file=base64.b64encode(b'content-one').decode());body.update(extra);return self.office.change(body)
 def test_multi_version_scope_receipt_and_backup(self):
  before=self.office.read()
  for removed_options in (dict(department=self.dep),dict(received=True)):
   with self.assertRaises(ValidationError):self.upload(**removed_options)
   self.assertEqual(self.office.read(),before)
  r=self.upload();first=r['files'][0];self.assertEqual(first['department'],'')
  with self.store.connect() as c:
   c.execute('UPDATE office_files SET department=? WHERE id=?',(self.dep,first['id']))
  r=self.upload(note='修订稿',file=base64.b64encode(b'content-two').decode());self.assertEqual(len(r['files']),2);self.assertNotEqual(r['files'][0]['id'],r['files'][1]['id'])
  self.assertEqual(Attachments(self.store).get(first['id'])['content'],b'content-one')
  copy=Store(self.store.backup(Path(self.temp.name)/'backups'))
  dest=Store(Path(self.temp.name)/'restored.sqlite3')
  with copy.connect() as source,dest.connect() as target:
   target.executemany('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?)',[tuple(r) for r in source.execute('SELECT * FROM versions')])
   Office(dest).restore_into(source,target)
  self.assertEqual(Attachments(dest).get(first['id'])['content'],b'content-one')
  self.assertEqual(Attachments(dest).get(first['id'])['department'],self.dep)
  self.assertEqual(len(Office(dest).read()['files']),2)
 def test_invalid_upload_is_atomic_and_delete_protection(self):
  for extra in [dict(name='../bad.txt'),dict(name='bad.html'),dict(file='garbage'),dict(department='missing'),dict(reported='bad'),dict(file='')]:
   with self.assertRaises(ValidationError):self.upload(**extra)
  self.assertEqual(self.office.read()['files'],[])
  r=self.upload();revision=r['revision'];fid=r['files'][0]['id']
  with self.assertRaises(Conflict):self.upload(revision=revision-1)
  with self.assertRaises(ValidationError):self.office.change(dict(action='delete',id=self.row['id'],revision=revision))
  altered=dict(r['items'][0],targets=[])
  saved=self.office.change(dict(action='save',item=altered,revision=revision))
  self.assertEqual(saved['items'][0]['targets'],[self.dep])
  self.office.change(dict(action='file-delete',file_id=fid,revision=saved['revision']))
  self.assertEqual(self.office.read()['files'],[])
 def test_empty_old_backup_clears_attachments(self):
  self.upload();old=Store(Path(self.temp.name)/'old.sqlite3')
  with old.connect() as source,self.store.connect() as dest:Office(self.store).restore_into(source,dest)
  self.assertEqual(self.office.read()['files'],[])

if __name__=='__main__':unittest.main()
