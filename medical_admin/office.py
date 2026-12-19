"""Personal office ledger sharing the platform database, auth and complete backups."""
import hmac
import json
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from .db import ValidationError, Conflict, iso
from .metrics import office_work_item_metrics
from .schema import is_employed
from .migrations import (mark_office_version, office_legacy_summary, office_version,
                         office_workflow_summary, office_workflow_version, run_migration, table_exists)

KINDS = ('tasks', 'docs', 'meetings', 'records', 'collab', 'collections')
STATUSES = ('待处理', '进行中', '待反馈', '已完成')
CHECKLIST_ACTIONS = ('checklist-add', 'checklist-set', 'checklist-delete')

def normalize_checklist(entries):
 if not isinstance(entries,list) or len(entries)>50:
  raise ValidationError('子项清单须为数组，最多50项')
 clean=[]
 seen=set()
 for entry in entries:
  if not isinstance(entry,dict):raise ValidationError('子项格式无效')
  key,text=entry.get('id'),entry.get('text')
  done,at=entry.get('done'),entry.get('at')
  if not isinstance(key,str) or not key.strip() or key in seen:raise ValidationError('子项编号缺失或重复')
  if not isinstance(text,str) or not 1<=len(text.strip())<=120:raise ValidationError('子项文字须为1–120字')
  if type(done) is not bool:raise ValidationError('子项完成状态须为布尔值')
  try:
   if not isinstance(at,str) or len(at)<=10:raise ValueError
   datetime.fromisoformat(at)
  except ValueError:raise ValidationError('子项操作时间无效') from None
  seen.add(key)
  clean.append(dict(id=key,text=text.strip(),done=done,at=at))
 return clean

def updated_checklist(row,body,now):
 entries=row.get('checklist',[])
 if not isinstance(entries,list):raise ValidationError('子项清单格式无效')
 entries=entries.copy()
 if body['action']=='checklist-add':
  entries.append(dict(id=str(uuid.uuid4()),text=body.get('text'),done=False,at=now))
 else:
  key=body.get('sub_id')
  if not isinstance(key,str) or not key.strip():raise ValidationError('子项编号无效')
  for index,entry in enumerate(entries):
   if isinstance(entry,dict) and entry.get('id')==key:
    if body['action']=='checklist-delete':entries.pop(index)
    else:entries[index]=dict(entry,done=body.get('done'),at=now)
    break
  else:raise ValidationError('子项不存在，请刷新')
 return normalize_checklist(entries)

class Office:
 def __init__(self, store):self.store=store
 def rows(self,c):
  if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='office_items'").fetchone():return []
  return [json.loads(r[0]) for r in c.execute('SELECT payload FROM office_items ORDER BY rowid')]
 def view(self,c,items):
  from .attachments import Attachments
  return dict(items=[item if 'checklist' in item else dict(item,checklist=[]) for item in items],files=Attachments(self.store).rows(c),revision=self.store.revision(c),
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
 def context(self):
  at=self.store.local_now().date().isoformat()
  with self.store.connect() as c:
   c.execute('BEGIN')
   snapshot=self.store.snapshot(c,at,entities=('departments','people','rotations'))
  departments=snapshot['departments']
  office_ids={dep['id'] for dep in departments.values() if dep['name']=='医务科'}
  owners=[p['name'] for p in self.store.people_with_placements(snapshot,at)
          if is_employed(p) and (p['current_department'] or p['department']) in office_ids]
  return dict(departments=list(departments.values()),owners=owners)
 def work_items(self):
  with self.store.connect() as c:
   c.execute('BEGIN')
   office_version(c)
   version=office_workflow_version(c)
   items=self.rows(c)
   today=self.store.local_now().date()
   kpis=office_work_item_metrics(
    items,{},today=today,start=today,end=today,local_time=self.store.local_time)['kpis']
   return dict(self.view(c,items),kpis=kpis,requires_migration=version is None)
 def work_item_summary(self, start, end, *, owner=None):
  start_day, end_day = (date.fromisoformat(iso(value)) for value in (start, end))
  if start_day > end_day:raise ValidationError('起始日期不得晚于结束日期')
  with self.store.connect() as connection:
   connection.execute('BEGIN')
   office_version(connection)
   version = office_workflow_version(connection)
   creation_dates = dict(connection.execute('SELECT item,created_at FROM office_work_item_dates')) if version else {}
   items = self.rows(connection)
   result = office_work_item_metrics(items, creation_dates, today=self.store.local_now().date(),
                                     start=start_day, end=end_day, local_time=self.store.local_time, owner=owner)
   included = set(result['detail_ids'])
   result['items'] = [dict(item, created_at=creation_dates.get(item['id']))
                      for item in items if item['id'] in included]
   result['revision'] = self.store.revision(connection)
   return result
 def normalize(self,row,departments,*,include_receipts=True):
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
  out['checklist']=normalize_checklist(row.get('checklist',[]))
  if not include_receipts:return out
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
 def normalize_import(self, row, departments, mapping):
  if not isinstance(row,dict):raise ValidationError('办公记录格式无效')
  row=dict(row)
  if 'department' in mapping:
   if not isinstance(mapping['department'],str) or not mapping['department']:
    raise ValidationError('请选择启用的负责科室')
   row['department']=mapping['department']
  if 'targets' in mapping:row['targets']=mapping['targets']
  if 'target_ids' in mapping:
   target_ids=mapping['target_ids']
   received=row.get('received',{})
   if ('targets' not in mapping or not isinstance(target_ids,dict)
       or not isinstance(received,dict) or set(target_ids)-set(received)
       or any(not isinstance(identifier,str) for identifier in target_ids.values())):
    raise ValidationError('收件科室映射无效')
   pairs=[(target_ids.get(key,key),stamp) for key,stamp in received.items()]
   if len({key for key,_ in pairs})!=len(pairs):
    raise ValidationError('收件科室不能合并到同一个科室')
   row['received']=dict(pairs)
  if 'targets' in mapping and isinstance(row['targets'],list) and isinstance(row.get('received'),dict):
   if any(key not in row['targets'] for key in row['received']):
    raise ValidationError('已有收件时间，请明确映射其科室')
  normalized=self.normalize(row,departments)
  if any(departments[key]['status']!='启用' for key in normalized['targets']):
   raise ValidationError('应报科室已停用，请明确选择启用科室')
  if normalized['department']:
   if departments[normalized['department']]['status']!='启用':
    raise ValidationError('负责科室已停用，请明确选择启用科室')
  elif normalized['dept']:
   matches=[dep for dep in departments.values() if dep['name']==normalized['dept']]
   if len(matches)>1:raise ValidationError('负责科室有同名记录，请明确选择')
   if matches:
    if matches[0]['status']!='启用':
     raise ValidationError('负责科室已停用，请明确选择启用科室')
    normalized['department']=matches[0]['id']
   elif isinstance(row.get('dept'),str):
    if len(row['dept'])>10000:raise ValidationError('办公记录内容过长')
    normalized['dept']=row['dept']
  return normalized

 def import_plan(self,c,body,at):
  version=office_version(c)
  revision=self.store.revision(c)
  if type(body.get('revision')) is not int or body['revision']!=revision:
   raise Conflict('数据已变化，请刷新后重试')
  backup=body.get('backup')
  if (not isinstance(backup,dict) or type(backup.get('version')) is not int or backup['version']!=1
      or not isinstance(backup.get('items'),list) or not 1<=len(backup['items'])<=5000):
   raise ValidationError('请选择旧工作台或本工作台导出的JSON备份（1–5000条）')
  mappings=body.get('mappings',{})
  if not isinstance(mappings,dict) or any(
      not isinstance(fields,dict) or fields.keys()-{'department','targets','target_ids'}
      for fields in mappings.values()):
   raise ValidationError('办公科室映射格式无效')
  departments=self.store.snapshot(c,at)['departments']
  existing=self.rows(c)
  lookup={row['id']:row for row in existing}
  if len(lookup)!=len(existing):raise ValidationError('当前办公编号重复')
  additions,items,lines,seen={},{},[],set()
  for number,raw in enumerate(backup['items'],1):
   value=raw.get('id') if isinstance(raw,dict) else None
   identifier=str(value).strip() if value is not None else ''
   line=dict(row=number,id=identifier[:160],action='add')
   lines.append(line)
   try:
    if not identifier or identifier in seen:raise ValidationError('迁入记录编号缺失或重复')
    seen.add(identifier)
    item=self.normalize_import(raw,departments,mappings.get(identifier,{}))
    items[identifier]=item
    if identifier in lookup:
     try:
      saved=self.normalize_import(lookup[identifier],departments,{})
     except ValidationError:
      saved=self.normalize(lookup[identifier],departments)
     if self.normalize(saved,departments)!=self.normalize(item,departments):
      line.update(action='conflict',reason='编号已存在且内容不同，保留当前记录')
     else:line['action']='skip'
    else:additions[identifier]=item
    if not item['department'] and item['dept']:
     line['pending']=True
     line.setdefault('reason','负责科室待匹配，保留原名称')
   except ValidationError as error:
    line.update(action='invalid',reason=str(error))
  if mappings.keys()-seen:raise ValidationError('科室映射含有来源中不存在的办公编号')
  graph=self.parent_errors(lookup|additions)
  for line in lines:
   if line['action'] in ('add','skip') and line['id'] in graph:
    line.update(action='invalid',reason=graph[line['id']])
  graph_error=next(iter(graph.values()),'')
  blocked=bool(graph_error) or any(line['action'] in ('invalid','conflict') for line in lines)
  report=dict(source='legacy-office-json-v1',rows=lines,blocked=blocked,attachments_included=False,
              added=sum(line['action']=='add' for line in lines),
              skipped=sum(line['action']=='skip' for line in lines),
              conflicts=sum(line['action']=='conflict' for line in lines),
              pending=sum(bool(line.get('pending')) for line in lines))
  if graph_error:report['graph_error']=graph_error
  legacy_summary=office_legacy_summary(self,c,departments) if version is None and not blocked else None
  return dict(revision=revision,report=report,items=list(items.values()),
              additions=list(additions.values()),legacy_summary=legacy_summary)

 @staticmethod
 def parent_errors(lookup):
  """Memoize parent-chain results so a large legacy chain is checked once."""
  results={}
  for identifier in lookup:
   current=identifier
   chain=set()
   while current and current not in results:
    if current not in lookup:
     results[current]='关联工作不存在，请核对来源编号'
     break
    if current in chain:
     results[current]='关联工作不能形成循环'
     break
    chain.add(current)
    current=lookup[current].get('parent') or ''
   reason=results.get(current,'')
   results.update(dict.fromkeys(chain,reason))
  return {identifier:reason for identifier,reason in results.items() if identifier in lookup and reason}

 @staticmethod
 def import_token(body, at, key):
  text=json.dumps([body.get('revision'),at,body.get('backup'),body.get('mappings',{})],
                  sort_keys=True,separators=(',',':'))
  return hmac.digest(key,text.encode('utf-8'),'sha256').hex()

 @staticmethod
 def require_importable(plan):
  report=plan['report']
  if report['blocked']:
   reason=next((line['reason'] for line in report['rows'] if line['action'] in ('invalid','conflict')),
               report.get('graph_error','办公迁入预览存在阻断项'))
   raise ValidationError(reason)

 def preview_import(self,body,key=None):
  with self.store.connect() as c:
   c.execute('BEGIN')
   at=(self.store.local_now().date() if key is not None else date.today()).isoformat()
   plan=self.import_plan(c,body,at)
   items=plan['items']
   result=dict(count=len(body['backup']['items']),added=plan['report']['added'],
               matched=sum(bool(row['department']) for row in items),
               items=items,revision=plan['revision'])
   if key is None:
    self.require_importable(plan)
   else:
    result['report']=plan['report']
    if not plan['report']['blocked']:result['preview_token']=self.import_token(body,at,key)
   return result

 def confirm_import(self,body,key=None,*,folder=None):
  def prepare(c,when):
   at=(when.date() if key is not None else date.today()).isoformat()
   if key is not None:
    token=body.get('preview_token')
    expected=self.import_token(body,at,key)
    if not isinstance(token,str) or not hmac.compare_digest(token.encode('utf-8'),expected.encode('ascii')):
     raise Conflict('迁入来源、科室映射、日期或修订号已变化，请重新预览')
   plan=self.import_plan(c,body,at)
   self.require_importable(plan)
   return plan

  def write(c,plan,when,backup):
   additions=plan['additions']
   report=plan['report']
   if additions:
    c.execute('CREATE TABLE IF NOT EXISTS office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
    c.executemany('INSERT INTO office_items VALUES(?,?)',
                  [(row['id'],json.dumps(row,ensure_ascii=False)) for row in additions])
   counts={field:report[field] for field in ('added','skipped','conflicts','pending')}
   if plan['legacy_summary'] is not None:
    mark_office_version(c,when,plan['legacy_summary'])
   now=when.isoformat(timespec='seconds')
   c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
             (now,'日常办公',json.dumps(dict(action='import',source=report['source'],**counts))))
   result=self.view(c,self.rows(c))
   if key is not None:result['report']=dict(report,imported_at=now)
   return result

  return run_migration(self.store,'office-import',prepare,write,folder=folder)
 def normalize_work_item(self,item,departments):
  if not isinstance(item,dict) or item.get('id'):
   raise ValidationError('此入口只用于新建工作事项')
  fields={key:item.get(key,'') for key in ('title','date','owner','department','dept','content')}
  priority=item.get('priority','中')
  if any(not isinstance(value,str) for value in fields.values()) or not isinstance(priority,str):
   raise ValidationError('请核对工作事项字段格式')
  if len(fields['owner'].strip())>80:
   raise ValidationError('经办人最多80字')
  department=fields['department'].strip()
  if department and departments.get(department,{}).get('status')!='启用':
   raise ValidationError('请核对启用的配合科室')
  if item.get('targets') or item.get('received'):
   raise ValidationError('新建事项不支持科室收件')
  return self.normalize(dict(fields,kind='tasks',status='待处理',priority=priority,checklist=item.get('checklist',[])),
                        departments,include_receipts=False)

 @staticmethod
 def receipt_before(c,revision,identifier,department,current):
  latest=c.execute('SELECT action,detail FROM audit WHERE seq=?',(revision,)).fetchone()
  message='收件操作已过期，请刷新后重试'
  if latest is None or latest['action']!='日常办公':
   raise Conflict(message)
  try:
   detail=json.loads(latest['detail'])
   change=detail['receipt']
   before=change['before']
   if (detail['action']!='receive' or change['item']!=identifier
       or change['department']!=department or change['after']!=current):
    raise Conflict(message)
   if before is not None:
    datetime.fromisoformat(before)
  except (KeyError,TypeError,ValueError) as error:
   raise Conflict(message) from error
  return before
 def change(self,body):
  from .attachments import Attachments
  action=body.get('action')
  if action in ('receive','receive-undo'):raise ValidationError('科室收件已停用')
  if action in ('upload','file-delete'):return Attachments(self.store).change(body)
  if action=='preview':return self.preview_import(body)
  if action=='import':return self.confirm_import(body)
  with self.store.connect() as c:
   c.execute('BEGIN IMMEDIATE')
   office_version(c)
   revision=self.store.revision(c)
   if body.get('revision')!=revision:raise Conflict('数据已变化，请刷新后重试')
   now=self.store.timestamp()
   if action not in CHECKLIST_ACTIONS:
    department_date=now[:10] if action=='work-save' else date.today().isoformat()
    departments=self.store.snapshot(c,department_date)['departments']
   rows=self.rows(c);lookup={r['id']:r for r in rows}
   work_item_version = office_workflow_version(c)
   created_id = deleted_id = None
   if action in CHECKLIST_ACTIONS:
    identifier=body.get('id')
    if not isinstance(identifier,str) or identifier not in lookup:raise ValidationError('记录不存在，请刷新')
    row=lookup[identifier]
    row['checklist']=updated_checklist(row,body,now)
   elif action=='note':
    previous=lookup.get(body.get('id'))
    if not previous:raise ValidationError('记录不存在，请刷新')
    row=self.normalize(previous,departments,include_receipts=False)
    text=body.get('text','')
    if not isinstance(text,str) or not 1<=len(text.strip())<=2000:raise ValidationError('备注须为1–2000字')
    row['notes'].append(dict(text=text.strip(),at=now))
    if len(row['notes'])>2000:raise ValidationError('备注已达2000条，请先归档事项')
   elif action=='work-save':
    if not work_item_version:
     raise Conflict('请先完成工作事项数据迁移')
    row=self.normalize_work_item(body.get('item'),departments)
    row['id']=created_id='O-'+str(uuid.uuid4())
    rows.append(row)
   elif action=='save':
    item=body.get('item')
    row=self.normalize(item,departments,include_receipts=False)
    if row['id'] and row['id'] not in lookup:raise ValidationError('记录不存在，请刷新')
    previous=lookup.get(row['id'],{})
    if (row['kind']=='collections' and previous.get('kind')!='collections') or (
        not previous and (item.get('targets') or item.get('received'))):
     raise ValidationError('新建事项不支持科室收件')
    linked=Attachments(self.store).rows(c)
    if any(f['item']==row['id'] and f['department'] and
           (row['kind']!='collections' or f['department'] not in previous.get('targets',[])) for f in linked):
     raise ValidationError('事项仍有科室报送附件，请保留原事项类型')
    row['notes']=previous.get('notes',[])
    row['completed_at']=(previous.get('completed_at','') if previous.get('status')=='已完成' else now) if row['status']=='已完成' else ''
    if not row['id']:
     row['id'] = created_id = 'O-'+str(uuid.uuid4())
   elif action=='delete':
    record_id=body.get('id')
    if record_id not in lookup:raise ValidationError('记录不存在')
    if any(f['item']==record_id for f in Attachments(self.store).rows(c)):raise ValidationError('事项仍有附件，请先另存或删除附件再删除事项')
    rows=[dict(r,parent='' if r['parent']==record_id else r['parent']) for r in rows if r['id']!=record_id]
    deleted_id = record_id
   else:raise ValidationError('办公操作无效')
   if action in ('note','save'):
    for field in ('targets','received'):
     if field in previous:row[field]=previous[field]
    if previous:
     if 'checklist' in previous:row['checklist']=previous['checklist']
     else:row.pop('checklist',None)
    lookup[row['id']]=row;rows=list(lookup.values())
   c.execute('CREATE TABLE IF NOT EXISTS office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
   if action=='work-save':
    c.execute('INSERT INTO office_items VALUES(?,?)',(created_id,json.dumps(row,ensure_ascii=False)))
   elif action in CHECKLIST_ACTIONS:
    c.execute('UPDATE office_items SET payload=? WHERE id=?',(json.dumps(row,ensure_ascii=False),row['id']))
   else:
    self.validate(rows)
    c.execute('DELETE FROM office_items')
    c.executemany('INSERT INTO office_items VALUES(?,?)',[(r['id'],json.dumps(r,ensure_ascii=False)) for r in rows])
   if work_item_version and created_id:
    c.execute('INSERT INTO office_work_item_dates(item,created_at) VALUES(?,?)', (created_id, now))
   if work_item_version and deleted_id:
    c.execute('DELETE FROM office_work_item_dates WHERE item=?', (deleted_id,))
   detail=dict(action=action,count=len(rows))
   c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
             (now,'日常办公',json.dumps(detail,ensure_ascii=False)))
   response=self.view(c,rows)
   if action=='work-save':response['item_id']=created_id
   return response
 def validate_restore_items(self,connection,items):
  departments=self.store.snapshot(connection,date.today().isoformat(),entities=('departments',))['departments']
  rows=[self.normalize(row,departments) for row in items]
  self.validate(rows)
  return rows

 def restore_into(self,source,dest):
  original=self.rows(source)
  rows=self.validate_restore_items(dest,original)
  if office_workflow_version(source):
   # Validate with the existing rules and restore the original stored payloads.
   office_workflow_summary(source)
   stored = (source.execute('SELECT id,payload FROM office_items ORDER BY rowid').fetchall()
             if table_exists(source, 'office_items') else ())
  else:
   for row,prior in zip(rows,original):
    for field in ('targets','received','checklist'):
     if field not in prior:row.pop(field)
   stored = [(row['id'],json.dumps(row,ensure_ascii=False)) for row in rows]
  dest.execute('CREATE TABLE IF NOT EXISTS office_items(id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
  dest.execute('DELETE FROM office_items')
  dest.executemany('INSERT INTO office_items VALUES(?,?)',stored)

  from .attachments import Attachments
  Attachments(self.store).restore_into(source,dest)
