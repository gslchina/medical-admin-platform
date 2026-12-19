"""Local attachment bytes and metadata share the complete SQLite backup."""
import base64
import hashlib
import json
import re
import secrets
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


class ConsultationArchive:
    """Password-protected originals. Only ciphertext and a wrapped key go into SQLite."""
    FIELDS = 'id,item,partner,slot,uploaded,extension,size'
    SLOTS = ('邀请证明','纸质审批原档','钉钉审批原档','随附材料','联系凭证','审批截图')
    FORMAT = b'consultation-v1'
    ERROR = '原档密码不正确或资料校验失败'

    @staticmethod
    def available():
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            return bool(AESGCM and hasattr(hashlib,'pbkdf2_hmac'))
        except (ImportError,OSError):
            return False

    @staticmethod
    def wrapped(c):
        rows = c.execute('SELECT version,wrapped FROM consultation_key').fetchall()
        if not rows:return None
        if len(rows)!=1 or rows[0][0]!=1 or not isinstance(rows[0][1],bytes) or len(rows[0][1])!=76:
            raise ValidationError('会诊原档密钥记录不完整')
        return rows[0][1]

    @classmethod
    def _unlock(cls,c,body,*,initialize=False):
        if not cls.available():raise ValidationError('本机缺少原档保护组件，不能保存或打开原档')
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        password = body.get('password')
        if (not isinstance(password,str) or not 12<=len(password)<=128 or not password.strip()
                or re.search(r'[\ud800-\udfff]',password)):
            raise ValidationError('请输入 12 至 128 字的独立原档密码')
        wrapped = cls.wrapped(c)
        if not wrapped:
            if not initialize or c.execute('SELECT 1 FROM consultation_files LIMIT 1').fetchone():
                raise ValidationError('会诊原档缺少密钥记录')
            if body.get('confirm')!=password:raise ValidationError('两次原档密码输入不一致')
        salt = wrapped[:16] if wrapped else secrets.token_bytes(16)
        kek = AESGCM(hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),salt,600_000,dklen=32))
        if not wrapped:
            nonce = secrets.token_bytes(12)
            wrapped = salt+nonce+kek.encrypt(nonce,AESGCM.generate_key(bit_length=256),cls.FORMAT)
            c.execute('INSERT INTO consultation_key(version,wrapped) VALUES(1,?)',(wrapped,))
        try:
            return AESGCM(kek.decrypt(wrapped[16:28],wrapped[28:],cls.FORMAT)),wrapped
        except InvalidTag as error:
            raise ValidationError(cls.ERROR) from error

    @classmethod
    def _associated(cls,meta):
        return cls.FORMAT+json.dumps([meta[k] for k in cls.FIELDS.split(',')],separators=(',',':')).encode('utf-8')

    @classmethod
    def _check(cls,file,wrapped):
        raw=file['content']
        if (not wrapped or not isinstance(raw,bytes) or type(file['size']) is not int
                or not 0<file['size']<=LIMIT or not file['size']+28<len(raw)<=file['size']+2048
                or file['extension'] not in TYPES or file['slot'] not in cls.SLOTS
                or hashlib.sha256(wrapped+cls._associated(file)+raw).hexdigest()!=file['digest']):
            raise ValidationError('会诊原档不完整或校验失败')

    @classmethod
    def upload(cls,c,event,body,now):
        if set(body)-{'action','id','partner','revision','slot','name','file','password','confirm'}:
            raise ValidationError('请核对会诊原档字段')
        hospital=next((p for p in event['partners'] if p['id']==body.get('partner')),None)
        slot=body.get('slot')
        if (not hospital or slot not in cls.SLOTS
                or slot.endswith('审批原档') and slot!=hospital['method']+'审批原档'):
            raise ValidationError('请核对会诊医院、审批途径和原档类别')
        name=body.get('name','')
        if not isinstance(name,str) or re.search(r'[\ud800-\udfff]',name):
            raise ValidationError('原档文件名无效')
        ext=PurePosixPath(name).suffix.lower()
        try:raw=base64.b64decode(body.get('file',''),validate=True)
        except (TypeError,ValueError):raise ValidationError('原档内容无效')
        if not 0<len(raw)<=LIMIT or not classify_attachment(name,TYPES.get(ext,''),raw)[0]:
            raise ValidationError('请核对文件名与类型，单个文件须非空且不超过 10 MB')
        cipher,wrapped=cls._unlock(c,body,initialize=True)
        meta=dict(id=str(uuid.uuid4()),item=event['id'],partner=hospital['id'],slot=slot,
                  uploaded=now,extension=ext,size=len(raw))
        # Bind the owner, material type and version to the encrypted original.
        aad=cls._associated(meta)
        nonce=secrets.token_bytes(12)
        header=json.dumps([name,hashlib.sha256(raw).hexdigest()],ensure_ascii=False).encode('utf-8')
        sealed=nonce+cipher.encrypt(nonce,header+b'\n'+raw,aad)
        digest=hashlib.sha256(wrapped+aad+sealed).hexdigest()
        c.execute('INSERT INTO consultation_files VALUES(?,?,?,?,?,?,?,?,?)',
                  tuple(meta[k] for k in cls.FIELDS.split(','))+(digest,sealed))
        c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                  (now,'会诊原档留存',json.dumps(dict(id=event['id'],file=meta['id']))))
        return meta['id']

    @classmethod
    def open_file(cls,c,body,now):
        if not isinstance(body,dict) or body.get('mode') not in ('preview','download'):
            raise ValidationError('请选择预览或下载')
        row=c.execute('SELECT * FROM consultation_files WHERE id=? AND item=?',
                      (body.get('file'),body.get('id'))).fetchone()
        if not row:raise ValidationError('找不到该会诊记录的原档')
        cipher,wrapped=cls._unlock(c,body)
        from cryptography.exceptions import InvalidTag
        cls._check(row,wrapped)
        sealed=row['content']
        try:
            clear=cipher.decrypt(sealed[:12],sealed[12:],cls._associated(row))
            header,raw=clear.split(b'\n',1)
            name,digest=json.loads(header)
        except (InvalidTag,ValueError,TypeError) as error:
            raise ValidationError(cls.ERROR) from error
        mime=TYPES[row['extension']]
        allowed,safe_mime,inline=classify_attachment(name,mime,raw)
        if not allowed or len(raw)!=row['size'] or hashlib.sha256(raw).hexdigest()!=digest:
            raise ValidationError('原档完整性校验失败')
        preview=body['mode']=='preview'
        if preview and not inline:raise ValidationError('该格式仅支持下载原件')
        if preview and mime=='application/pdf':
            result=(cls._pdf_page(raw,body.get('page',1)),'application/json; charset=utf-8',None)
        else:
            result=(raw,safe_mime,None if preview else name)
        c.execute('INSERT INTO consultation_access VALUES(?,?,?,?)',
                  (str(uuid.uuid4()),row['id'],now,'预览' if preview else '下载'))
        return result

    @staticmethod
    def _pdf_page(raw, number):
        # The app CSP disallows embedded PDF readers. Return one raster page, never a public URL.
        from io import BytesIO
        from contextlib import ExitStack
        from math import isfinite
        try:
            import pypdfium2 as pdf
            with ExitStack() as stack:
                doc=pdf.PdfDocument(raw)
                stack.callback(doc.close)
                if type(number) is not int or not 1<=number<=len(doc):raise ValidationError('原档页码无效')
                page=doc[number-1]
                stack.callback(page.close)
                size=page.get_size()
                if not all(isfinite(v) and 1<=v<=14400 for v in size):raise ValidationError('原档页面尺寸无效')
                bitmap=page.render(scale=min(2,2048/max(size)))
                stack.callback(bitmap.close)
                image=bitmap.to_pil()
                stack.callback(image.close)
                png=BytesIO()
                image.save(png,format='PNG')
                return dict(page=number,pages=len(doc),png=base64.b64encode(png.getvalue()).decode('ascii'))
        except ValidationError:raise
        except Exception as error:
            raise ValidationError('无法预览此 PDF，请核对文件和本机预览组件，或下载原件') from error

    @classmethod
    def validate_stored(cls,c,events):
        wrapped=cls.wrapped(c)
        seen=set()
        for f in c.execute('SELECT * FROM consultation_files'):
            cls._check(f,wrapped)
            event=events.get(f['item'])
            if (not event or not any(p['id']==f['partner'] for p in event['partners'])
                    or not isinstance(f['id'],str) or f['id'] in seen or not f['id']
                    or datetime.fromisoformat(f['uploaded']).utcoffset() is None):
                raise ValidationError('会诊原档标识、医院或时间无效')
            seen.add(f['id'])
        if bool(wrapped)!=bool(seen):raise ValidationError('会诊密钥与原档记录不一致')
        for r in c.execute('SELECT file,accessed,action FROM consultation_access'):
            if (r['file'] not in seen or r['action'] not in ('预览','下载')
                    or datetime.fromisoformat(r['accessed']).utcoffset() is None):
                raise ValidationError('会诊调阅记录无效')
