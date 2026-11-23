"""Personal office ledger sharing the platform database, auth and complete backups."""
import json
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from .db import ValidationError, Conflict, iso
from .migrations import office_version

KINDS = ('tasks', 'docs', 'meetings', 'records', 'collab', 'collections')
STATUSES = ('待处理', '进行中', '待反馈', '已完成')

class Office:
 def __init__(self, store):self.store=store
 def rows(self,c):
  if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='office_items'").fetchone():return []
  return [json.loads(r[0]) for r in c.execute('SELECT payload FROM office_items ORDER BY rowid')]
 def view(self,c,items):
  from .attachments import Attachments
  return dict(items=items,files=Attachments(self.store).rows(c),revision=self.store.revision(c),
              completed_months={item['id']:self.completed_month(item.get('completed_at')) for item in items})
 def completed_month(self,value):
  if not value:return None
  try:when=datetime.fromisoformat(value)
  except (ValueError,TypeError):return None
  if when.utcoffset() is not None:
   try:when=self.store.local_time(when)
   except (OverflowError,OSError):return None
  return f'{when.year:04d}-{when.month:02d}'
 def read(self):
  with self.store.connect() as c:
   c.execute('BEGIN')
   office_version(c)
   return self.view(c,self.rows(c))
 def normalize(self,row,departments):
  if not isinstance(row,dict):raise ValidationError('办公记录格式无效')
  out={k:str(row.get(k,'') if row.get(k) is not None else '').strip() for k in ('id','kind','title','date','status','priority','content','department','dept','parent','value','metric','unit')}
  if not out['title'] or len(out['title'])>120:raise ValidationError('标题须为1–120字')
  if any(len(v)>10000 for v in out.values()):raise ValidationError('办公记录内容过长')
  if len(out['id'])>160:raise ValidationError('编号过长')
  if out['kind'] not in KINDS or out['status'] not in STATUSES or out['priority'] not in ('高','中','低'):raise ValidationError('模块、状态或优先级无效')
  out['date']=iso(out['date'])
  if out['department']:
   dep=departments.get(out['department'])
   if not dep:raise ValidationError('关联科室不存在，请重新选择')
   out['dept']=dep['name']
  if out['kind']=='records':
   try:
    value=Decimal(out['value'])
    if not value.is_finite() or value<0 or value>Decimal('1e12') or value.as_tuple().exponent < -6:raise InvalidOperation()
   except (InvalidOperation,ValueError):raise ValidationError('指标数值须为0至一万亿的非负数，最多6位小数')
   out['value']=str(value)
  else:out['value']=''
  out['owner']=str(row.get('owner','')).strip()[:80]
  out['completed_at']=str(row.get('completed_at',''))
  if out['completed_at']:
   try:datetime.fromisoformat(out['completed_at'])
   except ValueError:raise ValidationError('办结时间无效')
  out['notes']=row.get('notes',[])
  if not isinstance(out['notes'],list) or len(out['notes'])>2000:raise ValidationError('推进备注格式无效')
  clean=[]
  for note in out['notes']:
   if not isinstance(note,dict) or not isinstance(note.get('text'),str) or not 1<=len(note['text'])<=2000:raise ValidationError('备注须为1–2000字')
   try:datetime.fromisoformat(note['at'])
   except (KeyError,ValueError,TypeError):raise ValidationError('备注时间无效')
   clean.append(dict(text=note['text'],at=note['at']))
  out['notes']=clean
  targets=row.get('targets',[])
  if not isinstance(targets,list) or len(targets)>1000 or any(not isinstance(t,str) or t not in departments for t in targets) or len(set(targets))!=len(targets):raise ValidationError('请核对专项应报科室名单')
  if out['kind']=='collections' and not targets:raise ValidationError('请至少选择一个应报科室')
  out['targets']=targets
  received=row.get('received',{})
  if not isinstance(received,dict):raise ValidationError('收件状态无效')
  out['received']={}
  for key,value in received.items():
   if key not in targets:continue
   try:datetime.fromisoformat(value)
   except (ValueError,TypeError):raise ValidationError('收件时间无效')
   out['received'][key]=value
  return out
 def validate(self,rows):
  lookup={r['id']:r for r in rows}
  if len(lookup)!=len(rows):raise ValidationError('办公编号重复')
  for row in rows:
   seen={row['id']};parent=row['parent']
   while parent:
    if parent in seen:raise ValidationError('关联工作不能形成循环')
    if parent not in lookup:raise ValidationError('关联工作不存在，请核对来源编号')
    seen.add(parent);parent=lookup[parent]['parent']
 def imported(self,data,departments):
  if not isinstance(data,dict) or data.get('version')!=1 or not isinstance(data.get('items'),list) or not 1<=len(data['items'])<=5000:raise ValidationError('请选择旧工作台或本工作台导出的JSON备份（1–5000条）')
  rows=[];ids=set()
  for row in data['items']:
   r=self.normalize(row,departments)
   if not r['id'] or r['id'] in ids:raise ValidationError('迁入记录编号缺失或重复')
   ids.add(r['id'])
   if not r['department']:
    matched=[d for d in departments.values() if d['name']==r['dept']]
    if len(matched)==1:r['department']=matched[0]['id']
   rows.append(r)
  self.validate(rows);return rows
 def change(self,body):
  from .attachments import Attachments
  if body.get('action') in ('upload','file-delete'):return Attachments(self.store).change(body)
  with self.store.connect() as c:
   c.execute('BEGIN IMMEDIATE')
   office_version(c)
   revision=self.store.revision(c)
   if body.get('revision')!=revision:raise Conflict('数据已变化，请刷新后重试')
   departments=self.store.snapshot(c,date.today().isoformat())['departments']
   rows=self.rows(c);lookup={r['id']:r for r in rows};action=body.get('action')
   now=self.store.timestamp() if action!='preview' else None
   if action in ('preview','import'):
    incoming=self.imported(body.get('backup'),departments)
    changed=[r for r in incoming if r['id'] in lookup and r!=self.normalize(lookup[r['id']],departments)]
    if changed:raise ValidationError('编号已存在且内容不同：'+changed[0]['title']+'。为避免覆盖，请在原记录中维护')
    if action=='preview':return dict(count=len(incoming),added=sum(r['id'] not in lookup for r in incoming),matched=sum(bool(r['department']) for r in incoming),items=incoming,revision=revision)
    lookup.update({r['id']:r for r in incoming});rows=list(lookup.values())
   elif action in ('note','receive'):
    previous=lookup.get(body.get('id'))
    if not previous:raise ValidationError('记录不存在，请刷新')
    row=self.normalize(previous,departments)
    if action=='note':
     text=body.get('text','')
     if not isinstance(text,str) or not 1<=len(text.strip())<=2000:raise ValidationError('备注须为1–2000字')
     row['notes'].append(dict(text=text.strip(),at=now))
     if len(row['notes'])>2000:raise ValidationError('备注已达2000条，请先归档专项')
    else:
     key=body.get('department')
     if row['kind']!='collections' or key not in row['targets']:raise ValidationError('该科室不在专项应报名单')
     if row['status']=='已完成':raise ValidationError('专项已办结，请重新打开后修改收件')
     if key in row['received']:del row['received'][key]
     else:row['received'][key]=now
    lookup[row['id']]=row;rows=list(lookup.values())
   elif action=='save':
    row=self.normalize(body.get('item'),departments)
    if row['id'] and row['id'] not in lookup:raise ValidationError('记录不存在，请刷新')
    previous=lookup.get(row['id'],{})
    linked=Attachments(self.store).rows(c)
    if any(f['item']==row['id'] and f['department'] and (row['kind']!='collections' or f['department'] not in row['targets']) for f in linked):raise ValidationError('科室仍有报送附件，请先处理附件再移出名单')
    row['notes']=previous.get('notes',[])
    row['received']={k:v for k,v in previous.get('received',{}).items() if k in row['targets']}
    row['completed_at']=(previous.get('completed_at','') if previous.get('status')=='已完成' else now) if row['status']=='已完成' else ''
    row['id']=row['id'] or 'O-'+str(uuid.uuid4());lookup[row['id']]=row;rows=list(lookup.values())
   elif action=='delete':
    record_id=body.get('id')
    if record_id not in lookup:raise ValidationError('记录不存在')
    if any(f['item']==record_id for f in Attachments(self.store).rows(c)):raise ValidationError('事项仍有附件，请先另存或删除附件再删除事项')
    rows=[dict(r,parent='' if r['parent']==record_id else r['parent']) for r in rows if r['id']!=record_id]
   else:raise ValidationError('办公操作无效')
   self.validate(rows)
   c.execute('CREATE TABLE IF NOT EXISTS office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
   c.execute('DELETE FROM office_items')
   c.executemany('INSERT INTO office_items VALUES(?,?)',[(r['id'],json.dumps(r,ensure_ascii=False)) for r in rows])
   c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',(now,'日常办公',json.dumps(dict(action=action,count=len(rows)),ensure_ascii=False)))
   return self.view(c,rows)
 def restore_into(self,source,dest):
  rows=self.rows(source)
  departments=self.store.snapshot(dest,date.today().isoformat())['departments']
  rows=[self.normalize(r,departments) for r in rows];self.validate(rows)
  dest.execute('CREATE TABLE IF NOT EXISTS office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
  dest.execute('DELETE FROM office_items')
  dest.executemany('INSERT INTO office_items VALUES(?,?)',[(r['id'],json.dumps(r,ensure_ascii=False)) for r in rows])

  from .attachments import Attachments
  Attachments(self.store).restore_into(source,dest)
