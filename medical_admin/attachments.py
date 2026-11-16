"""Local attachment bytes and metadata share the complete SQLite backup."""
import base64
import hashlib
import json
import uuid
from datetime import date,datetime
from pathlib import PurePosixPath
from .db import ValidationError,Conflict,iso

LIMIT=10*1024*1024
TYPES={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.gif':'image/gif','.txt':'text/plain; charset=utf-8','.csv':'text/csv; charset=utf-8','.doc':'application/msword','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','.xls':'application/vnd.ms-excel','.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','.ppt':'application/vnd.ms-powerpoint','.pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation','.zip':'application/zip','.7z':'application/x-7z-compressed','.rar':'application/vnd.rar'}
FIELDS='id,item,department,name,note,reported,uploaded,mime,size,sha256'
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
 def validate(self,meta,content,items):
  if not isinstance(meta['name'],str) or not 1<=len(meta['name'])<=180 or any(x in meta['name'] for x in ['/', '\\', '\r','\n','\x00']):raise ValidationError('文件名无效或过长')
  ext=PurePosixPath(meta['name']).suffix.lower()
  if ext not in TYPES or meta['mime']!=TYPES[ext]:raise ValidationError('不支持该文件类型，请使用PDF、Office文档、图片、文本或压缩包')
  if not isinstance(content,bytes) or not 0<len(content)<=LIMIT or meta['size']!=len(content) or meta['sha256']!=hashlib.sha256(content).hexdigest():raise ValidationError('附件为空、超过10MB或校验失败')
  if not isinstance(meta['note'],str) or len(meta['note'])>1000:raise ValidationError('附件备注最多1000字')
  iso(meta['reported'])
  try:datetime.fromisoformat(meta['uploaded'])
  except (TypeError,ValueError):raise ValidationError('附件上传时间无效')
  row=items.get(meta['item'])
  if not row:raise ValidationError('请先保存办公事项，再上传附件')
  if meta['department'] and (row['kind']!='collections' or meta['department'] not in row.get('targets',[])):raise ValidationError('报送科室不在该专项名单中')
 def change(self,body):
  from .office import Office
  with self.store.connect() as c:
   c.execute('BEGIN IMMEDIATE')
   if body.get('revision')!=self.store.revision(c):raise Conflict('数据已变化，请刷新附件列表后重试')
   items={r['id']:r for r in Office(self.store).rows(c)}
   if body.get('action')=='file-delete':
    file_id=body.get('file_id');row=c.execute('SELECT id FROM office_files WHERE id=?',(file_id,)).fetchone() if self.exists(c) else None
    if not row:raise ValidationError('附件不存在或已删除')
    c.execute('DELETE FROM office_files WHERE id=?',(file_id,))
   else:
    try:content=base64.b64decode(body.get('file',''),validate=True)
    except (ValueError,TypeError):raise ValidationError('附件内容无效')
    name=body.get('name','');ext=PurePosixPath(name).suffix.lower() if isinstance(name,str) else ''
    meta=dict(id=str(uuid.uuid4()),item=body.get('id'),department=body.get('department',''),name=name,note=body.get('note',''),reported=body.get('reported',date.today().isoformat()),uploaded=datetime.now().isoformat(timespec='seconds'),mime=TYPES.get(ext,''),size=len(content),sha256=hashlib.sha256(content).hexdigest())
    self.validate(meta,content,items);self.create(c)
    c.execute('INSERT INTO office_files VALUES(?,?,?,?,?,?,?,?,?,?,?)',tuple(meta[k] for k in FIELDS.split(','))+(content,))
    if body.get('received'):
     row=items[meta['item']]
     if not meta['department'] or row['status']=='已完成':raise ValidationError('仅未办结催收专项的科室附件可同时标记已收')
     row.setdefault('received',{})[meta['department']]=meta['uploaded']
     c.execute('UPDATE office_items SET payload=? WHERE id=?',(json.dumps(row,ensure_ascii=False),row['id']))
   c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',(datetime.now().isoformat(timespec='seconds'),'办公附件',body['action']))
  return Office(self.store).read()
 def restore_into(self,source,dest):
  from .office import Office
  items={r['id']:r for r in Office(self.store).rows(dest)}
  self.create(dest);dest.execute('DELETE FROM office_files')
  if self.exists(source):
   for row in source.execute('SELECT '+FIELDS+',content FROM office_files'):
    meta=dict(row);content=meta.pop('content');self.validate(meta,content,items)
    dest.execute('INSERT INTO office_files VALUES(?,?,?,?,?,?,?,?,?,?,?)',tuple(meta[k] for k in FIELDS.split(','))+(content,))
