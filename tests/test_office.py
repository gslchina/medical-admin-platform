import tempfile,unittest
from pathlib import Path
from medical_admin.db import Store,ValidationError,Conflict
from medical_admin.office import Office

class OfficeTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.store=Store(Path(self.temp.name)/'test.sqlite3');self.office=Office(self.store)
 def item(self,**patch):
  return dict(kind='tasks',title='合成任务',date='2026-11-16',status='待处理',priority='中',content='',department='',dept='医务科',parent='',value='',metric='',unit='',**patch)
 def test_save_concurrency_delete_and_backup(self):
  row=self.office.change({'action':'save','item':self.item(),'revision':0})['items'][0]
  child=self.item();child['parent']=row['id'];child['title']='落实'
  result=self.office.change({'action':'save','item':child,'revision':1});self.assertEqual(len(result['items']),2)
  with self.assertRaises(Conflict):self.office.change({'action':'delete','id':row['id'],'revision':1})
  result=self.office.change({'action':'delete','id':row['id'],'revision':2});self.assertEqual(result['items'][0]['parent'],'')
  backup=self.store.backup(Path(self.temp.name)/'backups');self.assertEqual(len(Office(Store(backup)).read()['items']),1)
 def test_import_atomic_idempotent_and_relations(self):
  source=self.item();source['id']='T001'
  child=self.item();child.update(id='C001',kind='collab',parent='T001')
  data={'version':1,'items':[source,child]}
  preview=self.office.change({'action':'preview','backup':data,'revision':0});self.assertEqual(preview['count'],2)
  self.assertEqual(self.office.read()['items'],[])
  result=self.office.change({'action':'import','backup':data,'revision':0});self.assertEqual(len(result['items']),2)
  result=self.office.change({'action':'import','backup':data,'revision':1});self.assertEqual(len(result['items']),2)
  data['items'][0]['date']='bad'
  with self.assertRaises(ValidationError):self.office.change({'action':'import','backup':data,'revision':2})
  self.assertEqual(len(self.office.read()['items']),2)
 def test_read_uses_one_revision_snapshot(self):
  self.office.change({'action':'save','item':self.item(),'revision':0})
  with self.store.connect() as c:c.execute('PRAGMA journal_mode=WAL')
  original=self.office.rows
  def concurrent(c):
   rows=original(c)
   item=dict(rows[0],title='另一窗口修改')
   Office(self.store).change({'action':'save','item':item,'revision':1})
   return rows
  self.office.rows=concurrent
  snapshot=self.office.read()
  self.assertEqual(snapshot['revision'],1)
  self.assertEqual(snapshot['items'][0]['title'],'合成任务')
  self.office.rows=original
  self.assertEqual(self.office.read()['revision'],2)
 def test_collection_receipts_notes_and_completion(self):
  dep=self.store.apply([dict(entity='departments',data=dict(name='合成科室',category='临床',status='启用'),effective='2026-01-01')])['ids'][0]
  stamps={dep:'2026-11-15T10:00:00'}
  item=self.item();item.update(id='LEGACY',kind='collections',targets=[dep],received=stamps,owner='合成经办人')
  result=self.office.change(dict(action='import',backup=dict(version=1,items=[item]),revision=1))
  row=result['items'][0]
  for action in ('receive','receive-undo'):
   with self.assertRaises(ValidationError):self.office.change(dict(action=action,id=row['id'],department=dep,revision=2))
  self.assertEqual(self.office.read(),result)
  result=self.office.change(dict(action='note',id=row['id'],text='合成推进记录',revision=2));self.assertEqual(result['items'][0]['notes'][0]['text'],'合成推进记录')
  row=result['items'][0];row['status']='已完成'
  result=self.office.change(dict(action='save',item=row,revision=3));self.assertTrue(result['items'][0]['completed_at'])
  self.assertEqual(result['items'][0]['notes'][0]['text'],'合成推进记录')
  with self.assertRaises(Conflict):self.office.change(dict(action='note',id=row['id'],text='不应写入',revision=3))
  reopened=self.office.change(dict(action='save',item=dict(result['items'][0],status='待处理'),revision=4))
  self.assertEqual(reopened['items'][0]['completed_at'],'')
  self.assertEqual(reopened['items'][0]['received'],stamps)
  self.assertEqual(reopened['items'][0]['targets'],[dep])
 def test_legacy_payload_import_skips_identical(self):
  import json
  item=self.item();item['id']='LEGACY'
  with self.store.connect() as c:
   c.execute('CREATE TABLE office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
   c.execute('INSERT INTO office_items VALUES(?,?)',('LEGACY',json.dumps(item)))
  result=self.office.change(dict(action='preview',revision=0,backup=dict(version=1,items=[item])))
  self.assertEqual(result['added'],0)
 def test_invalid_cycle_number_department(self):
  for patch in [{'value':'NaN','kind':'records'},{'date':'bad'},{'department':'missing'},{'status':'invalid'}]:
   row=self.item();row.update(patch)
   with self.assertRaises(ValidationError):self.office.change({'action':'save','item':row,'revision':0})
  a=self.item();a['id']='a';a['parent']='a'
  with self.assertRaises(ValidationError):self.office.change({'action':'preview','backup':{'version':1,'items':[a]},'revision':0})

if __name__=='__main__':unittest.main()
