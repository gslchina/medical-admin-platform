"""Local attachment bytes and metadata share the complete SQLite backup."""
import base64
import hashlib
import json
import re
import uuid
from datetime import date,datetime
from pathlib import PurePosixPath
from .db import ValidationError,Conflict,iso

LIMIT=10*1024*1024
TYPES={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.gif':'image/gif','.txt':'text/plain; charset=utf-8','.csv':'text/csv; charset=utf-8','.doc':'application/msword','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','.xls':'application/vnd.ms-excel','.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','.ppt':'application/vnd.ms-powerpoint','.pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation','.zip':'application/zip','.7z':'application/x-7z-compressed','.rar':'application/vnd.rar'}
FIELDS='id,item,department,name,note,reported,uploaded,mime,size,sha256'
TRAINING_FIELDS=FIELDS+',session,slot'

def classify_attachment(name,mime,content):
 """One upload/read/restore classification; legacy rejection becomes download only."""
 download=(False,'application/octet-stream',False)
 if not isinstance(name,str) or not 1<=len(name)<=180:return download
 if any(c in '/\\' or ord(c)<32 or ord(c)==127 for c in name):return download
 ext=PurePosixPath(name).suffix.lower()
 if ext not in TYPES or mime!=TYPES[ext]:return download
 if not isinstance(content,bytes):return download
 if ext in ('.png','.jpg','.jpeg','.gif','.webp'):
  signatures={'.png':content.startswith(b'\x89PNG\r\n\x1a\n'),
   '.jpg':content.startswith(b'\xff\xd8\xff'),'.jpeg':content.startswith(b'\xff\xd8\xff'),
   '.gif':content.startswith((b'GIF87a',b'GIF89a')),
   '.webp':content.startswith(b'RIFF') and content[8:12]==b'WEBP'}
  return (True,mime,True) if signatures[ext] else download
 if ext=='.pdf':
  marker=content[:1024].find(b'%PDF-')
  return (True,mime,True) if marker>=0 and b'<' not in content[:marker] else download
 # Normalize only the inspection copy; never alter stored/downloaded bytes.
 prefix=content[:256*1024]
 encoding='utf-8-sig'
 if prefix.startswith((b'\xff\xfe\x00\x00',b'\x00\x00\xfe\xff')):encoding='utf-32'
 elif prefix.startswith((b'\xff\xfe',b'\xfe\xff')):encoding='utf-16'
 text=prefix.decode(encoding,errors='replace').replace('\x00','').lstrip('\ufeff').lstrip()
 if ext not in ('.txt','.csv'):
  return download if text.startswith('<') else (True,mime,False)
 if re.match(r'<[a-z!?/]',text,re.I):return download
 if re.search(r'<(?:script|svg|iframe|object|embed|html)',text,re.I):
  return True,'application/octet-stream',False
 try:content.decode('utf-8')
 except UnicodeDecodeError:return True,'application/octet-stream',False
 return True,mime,ext=='.txt'


def response_type(file,view=False):
 _,mime,preview=classify_attachment(file['name'],file['mime'],file['content'])
 return mime,bool(view and preview)

class Attachments:
 def __init__(self,store):self.store=store
 @staticmethod
 def exists(c):return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='office_files'").fetchone())
 @staticmethod
 def create(c):c.execute('CREATE TABLE IF NOT EXISTS office_files(id TEXT PRIMARY KEY,item TEXT NOT NULL,department TEXT NOT NULL,name TEXT NOT NULL,note TEXT NOT NULL,reported TEXT NOT NULL,uploaded TEXT NOT NULL,mime TEXT NOT NULL,size INTEGER NOT NULL,sha256 TEXT NOT NULL,content BLOB NOT NULL)')
 def rows(self,c):return [dict(r) for r in c.execute('SELECT '+FIELDS+' FROM office_files ORDER BY uploaded,id')] if self.exists(c) else []
 def get(self,file_id):
  with self.store.connect() as c:
   row=c.execute('SELECT * FROM office_files WHERE id=?',(file_id,)).fetchone() if self.exists(c) else None
   if not row:raise ValidationError('附件不存在或已删除')
   return dict(row)
 def validate(self,meta,content,items,restoring=False):
  if not isinstance(meta['name'],str) or not 1<=len(meta['name'])<=180 or not isinstance(meta['mime'],str):raise ValidationError('文件名无效或过长')
  if not isinstance(content,bytes) or not 0<len(content)<=LIMIT or meta['size']!=len(content) or meta['sha256']!=hashlib.sha256(content).hexdigest():raise ValidationError('附件为空、超过10MB或校验失败')
  accepted,_,_=classify_attachment(meta['name'],meta['mime'],content)
  if not restoring and not accepted:raise ValidationError('附件名称、内容或类型不符合安全规则')
  if not isinstance(meta['note'],str) or len(meta['note'])>1000:raise ValidationError('附件备注最多1000字')
  iso(meta['reported'])
  try:datetime.fromisoformat(meta['uploaded'])
  except (TypeError,ValueError):raise ValidationError('附件上传时间无效')
  row=items.get(meta['item'])
  if not row:raise ValidationError('请先保存办公事项，再上传附件')
  if meta['department'] and (row['kind']!='collections' or meta['department'] not in row.get('targets',[])):raise ValidationError('报送科室不在该专项名单中')
 def prepare_upload(self,body,now,items):
  try:content=base64.b64decode(body.get('file',''),validate=True)
  except (ValueError,TypeError):raise ValidationError('附件内容无效')
  name=body.get('name','');ext=PurePosixPath(name).suffix.lower() if isinstance(name,str) else ''
  meta=dict(id=str(uuid.uuid4()),item=body.get('id'),department='',name=name,note=body.get('note',''),reported=body.get('reported',date.today().isoformat()),uploaded=now,mime=TYPES.get(ext,''),size=len(content),sha256=hashlib.sha256(content).hexdigest())
  self.validate(meta,content,items)
  return meta,content
 def change(self,body):
  from .office import Office
  action=body.get('action')
  if action=='upload' and (body.get('department') not in (None,'') or body.get('received')):
   raise ValidationError('仅可上传事项附件，科室报送和标记已收已停用')
  with self.store.connect() as c:
   c.execute('BEGIN IMMEDIATE')
   if body.get('revision')!=self.store.revision(c):raise Conflict('数据已变化，请刷新附件列表后重试')
   office=Office(self.store)
   items={r['id']:r for r in office.rows(c)}
   now=self.store.timestamp()
   if action=='file-delete':
    file_id=body.get('file_id');row=c.execute('SELECT item FROM office_files WHERE id=?',(file_id,)).fetchone() if self.exists(c) else None
    if not row:raise ValidationError('附件不存在或已删除')
    c.execute('DELETE FROM office_files WHERE id=?',(file_id,))
    item=items.get(row['item'],{})
    for note in item.get('notes',[]):
     if file_id in note.get('file_ids',[]):
      note['file_ids'].remove(file_id)
      if not note['file_ids']:note.pop('file_ids')
      c.execute('UPDATE office_items SET payload=? WHERE id=?',(json.dumps(item,ensure_ascii=False),item['id']))
   else:
    meta,content=self.prepare_upload(body,now,items);self.create(c)
    if 'note_index' in body:
     # Notes are append-only. Resolve the index in the same revision and transaction as the file.
     item=items[meta['item']]
     index=body['note_index']
     if type(index) is not int or not 0<=index<len(item.get('notes',[])):
      raise ValidationError('请重新选择本事项中的记录')
     item['notes'][index].setdefault('file_ids',[]).append(meta['id'])
     c.execute('UPDATE office_items SET payload=? WHERE id=?',(json.dumps(item,ensure_ascii=False),item['id']))
    c.execute('INSERT INTO office_files VALUES(?,?,?,?,?,?,?,?,?,?,?)',tuple(meta[k] for k in FIELDS.split(','))+(content,))
   c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',(now,'办公附件',body['action']))
   return office.view(c,office.rows(c))
 def restore_into(self,source,dest):
  from .office import Office
  items={r['id']:r for r in Office(self.store).rows(dest)}
  self.create(dest);dest.execute('DELETE FROM office_files')
  if self.exists(source):
   for row in source.execute('SELECT '+FIELDS+',content FROM office_files'):
    meta=dict(row);content=meta.pop('content');self.validate(meta,content,items,restoring=True)
    dest.execute('INSERT INTO office_files VALUES(?,?,?,?,?,?,?,?,?,?,?)',tuple(meta[k] for k in FIELDS.split(','))+(content,))
