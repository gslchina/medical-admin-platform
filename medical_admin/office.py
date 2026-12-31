"""Personal office ledger sharing the platform database, auth and complete backups."""
import hmac
import json
import re
import uuid
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from .db import ValidationError, Conflict, iso
from .metrics import office_work_item_metrics, selection
from .schema import is_employed
from .migrations import (mark_office_version, office_legacy_summary, office_version,
                         office_workflow_summary, office_workflow_version, run_migration, table_exists)

KINDS = ('tasks', 'docs', 'meetings', 'records', 'collab', 'collections', 'memos')
STATUSES = ('待处理', '进行中', '待反馈', '已完成')
CHECKLIST_ACTIONS = ('checklist-add', 'checklist-set', 'checklist-delete', 'checklist-assign')
WORK_FIELDS = ('follow_up','tags','owner_ids','responsible_dept_ids','important','related')

def brief_docx(text):
 """Create a text-only Word document in memory. Never include stored attachments."""
 if isinstance(text,str):text=text.replace('\r\n','\n').replace('\r','\n')
 if not isinstance(text,str) or not text.strip() or len(text)>1000000 or text.count('\n')>=20000:
  raise ValidationError('请填写简报正文，最多 100 万字、2 万行')
 if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]',text):
  raise ValidationError('正文包含 Word 不支持的字符，请核对')
 ns='http://schemas.openxmlformats.org'
 types=(f'<Types xmlns="{ns}/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>')
 rels=(f'<Relationships xmlns="{ns}/package/2006/relationships">'
       f'<Relationship Id="rId1" Type="{ns}/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
       '</Relationships>')
 paragraphs=[]
 for index,line in enumerate(text.split('\n')):
  style='<w:b/><w:sz w:val="32"/>' if index==0 else '<w:sz w:val="24"/>'
  paragraphs.append(f'<w:p><w:r><w:rPr><w:rFonts w:eastAsia="宋体"/>{style}</w:rPr>'
                    f'<w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>')
 document=(f'<w:document xmlns:w="{ns}/wordprocessingml/2006/main"><w:body>'
           +''.join(paragraphs)+'</w:body></w:document>')
 result=BytesIO()
 with ZipFile(result,'w',compression=ZIP_DEFLATED) as doc:
  for name,xml in [('[Content_Types].xml',types),('_rels/.rels',rels),('word/document.xml',document)]:
   doc.writestr(name,xml.encode('utf-8'))
 return result.getvalue()

def related_record(ref):
 """A user-selected destination. Never infer a relationship from free text."""
 if not isinstance(ref,dict) or set(ref)!={'kind','key'}:
  raise ValidationError('关联业务格式无效')
 kind,key=ref['kind'],ref['key']
 if kind not in ('consultations','training','ward') or not isinstance(key,str) or not key.strip() or len(key)>160:
  raise ValidationError('请选择有效的关联业务')
 if kind=='consultations' and (not re.fullmatch(r'[0-9]{4}-[0-9]{2}',key) or iso(key+'-01')[:7]!=key):
  raise ValidationError('请选择会诊月报月份')
 return dict(kind=kind,key=key)

def work_fields(row):
 fields={}
 if row.get('related') is not None:fields['related']=related_record(row['related'])
 if row.get('follow_up','')!='':fields['follow_up']=iso(row['follow_up'])
 if 'important' in row:
  if type(row['important']) is not bool:raise ValidationError('请核对重点标记')
  if row['important']:fields['important']=True
 for key,label in [('tags','标签'),('owner_ids','经办人'),('responsible_dept_ids','配合科室')]:
  values=row.get(key,[])
  if not isinstance(values,list) or len(values)>1000:raise ValidationError('请核对'+label+'列表')
  if any(not isinstance(v,str) or not v.strip() or len(v)>160 for v in values):
   raise ValidationError('请核对'+label+'内容')
  if values:fields[key]=list(dict.fromkeys(v.strip() for v in values))
 return fields

def assignment(entry):
 result={}
 for key in ('owner_id','department','follow_up'):
  value=entry.get(key,'')
  if not isinstance(value,str) or len(value)>160:raise ValidationError('请核对子项分工')
  if value:result[key]=iso(value) if key=='follow_up' else value
 return result

def work_links(row):
 children=row.get('checklist',[])
 owners=set(row.get('owner_ids',[]))|{item['owner_id'] for item in children if item.get('owner_id')}
 departments=set(row.get('responsible_dept_ids',[]))|{item['department'] for item in children if item.get('department')}
 return owners,departments

def note_details(note):
 result={}
 if 'file_ids' in note:
  values=note['file_ids']
  if not isinstance(values,list) or any(not isinstance(v,str) or not v for v in values):
   raise ValidationError('进展附件编号无效')
  if values:result['file_ids']=values
 if 'kind' in note:
  if note['kind'] not in ('要求','进展','备忘'):raise ValidationError('请核对记录类型')
  result['kind']=note['kind']
 if 'highlight' in note:
  if type(note['highlight']) is not bool:raise ValidationError('请核对亮点标记')
  if note['highlight']:result['highlight']=True
 return result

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
  clean.append(dict(id=key,text=text.strip(),done=done,at=at,**assignment(entry)))
 return clean

def updated_checklist(row,body,now):
 entries=row.get('checklist',[])
 if not isinstance(entries,list):raise ValidationError('子项清单格式无效')
 entries=entries.copy()
 if body['action']=='checklist-add':
  entries.append(dict(id=str(uuid.uuid4()),text=body.get('text'),done=False,at=now,**assignment(body)))
 else:
  key=body.get('sub_id')
  if not isinstance(key,str) or not key.strip():raise ValidationError('子项编号无效')
  for index,entry in enumerate(entries):
   if isinstance(entry,dict) and entry.get('id')==key:
    if body['action']=='checklist-delete':entries.pop(index)
    elif body['action']=='checklist-assign':
     entries[index]=dict(id=key,text=entry['text'],done=entry['done'],at=now,**assignment(body))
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
 def owner_choices(self,snapshot,at):
  office_ids={d['id'] for d in snapshot['departments'].values() if d['name']=='医务科' and d['status']=='启用'}
  return [dict(id=p['id'],name=p['name'],employee_no=p['employee_no'])
          for p in self.store.people_with_placements(snapshot,at)
          if is_employed(p) and (p['current_department'] or p['department']) in office_ids]
 def context(self):
  at=self.store.local_now().date().isoformat()
  with self.store.connect() as c:
   c.execute('BEGIN')
   snapshot=self.store.snapshot(c,at,entities=('departments','people','rotations'))
   choices=self.owner_choices(snapshot,at)
   training=[dict(id=r['id'],title=r['title'],department=r['department'],
                  date=r.get('start') or r['created'][:10],date_source='start' if r.get('start') else 'created')
             for r in Training._tasks(c).values() if r['kind']=='task']
   prior={key for row in self.rows(c) for key in work_links(row)[0]}
   prior.difference_update(v['id'] for v in choices)
   retained=[dict(id=p['id'],name=p['name'],employee_no=p['employee_no'],inactive=True)
             for p in snapshot['people'].values() if p['id'] in prior]
  return dict(departments=list(snapshot['departments'].values()),owners=[v['name'] for v in choices],
              owner_choices=choices+retained,training=training)
 def validate_links(self,c,at,row,previous):
  ref=row.get('related')
  if ref and ref!=previous.get('related'):
   if row['kind']=='memos':raise ValidationError('请先将备忘转为工作事项')
   if ref['kind']=='training' and Training._tasks(c).get(ref['key'],{}).get('kind')!='task':
    raise ValidationError('培训任务不存在，请重新选择')
   if ref['kind']=='ward' and not c.execute(
       "SELECT 1 FROM versions WHERE entity='wards' AND id=? LIMIT 1",(ref['key'],)).fetchone():
    raise ValidationError('病区不存在，请重新选择')
  owners,deps=work_links(row)
  old_owners,old_deps=work_links(previous)
  if not (owners-old_owners or deps-old_deps):return
  snapshot=self.store.snapshot(c,at,entities=('departments','people','rotations'))
  if (owners-old_owners)-{p['id'] for p in self.owner_choices(snapshot,at)}:
   raise ValidationError('请选择当前医务科经办人')
  if any(snapshot['departments'].get(key,{}).get('status')!='启用' for key in deps-old_deps):
   raise ValidationError('请选择启用的配合科室')
 def work_items(self):
  with self.store.connect() as c:
   c.execute('BEGIN')
   office_version(c)
   version=office_workflow_version(c)
   items=self.rows(c)
   today=self.store.local_now().date()
   kpis=office_work_item_metrics(
    items,{},today=today,start=today,end=today,local_time=self.store.local_time)['kpis']
   collections={r['id'] for r in items if r['kind']=='collections'}
   late=selection([key for key in kpis['overdue']['ids'] if key in collections])
   return dict(self.view(c,items),kpis=kpis,collection_overdue=late,requires_migration=version is None)
 def work_item_summary(self, start, end, *, owner=None, person=None, department=None, tag=None):
  start_day, end_day = (date.fromisoformat(iso(value)) for value in (start, end))
  if start_day > end_day:raise ValidationError('起始日期不得晚于结束日期')
  with self.store.connect() as connection:
   connection.execute('BEGIN')
   office_version(connection)
   version = office_workflow_version(connection)
   creation_dates = dict(connection.execute('SELECT item,created_at FROM office_work_item_dates')) if version else {}
   items = self.rows(connection)
   if person or department or tag:
    def matches(row):
     owners,deps=work_links(row)
     return ((not person or person in owners)
             and (not department or department in deps or department==row.get('department')
                  or department in row.get('targets',[]))
             and (not tag or tag in row.get('tags',[])))
    items=[row for row in items if matches(row)]
   result = office_work_item_metrics(items, creation_dates, today=self.store.local_now().date(),
                                     start=start_day, end=end_day, local_time=self.store.local_time, owner=owner)
   included = set(result['detail_ids'])
   progress=result.pop('period_notes')
   result['items'] = [dict(item, created_at=creation_dates.get(item['id']),
                           period_note_indexes=progress.get(item['id'],[]))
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
  if out['date'] or out['kind'] not in ('tasks','memos'):out['date']=iso(out['date'])
  out.update(work_fields(row))
  if out['kind']=='memos' and 'related' in out:raise ValidationError('备忘不能直接关联业务')
  if out['kind']=='memos' or 'memo_source' in row:
   source=row.get('memo_source')
   if not isinstance(source,dict) or not all(isinstance(source.get(k),str) for k in ('title','content','at')):
    raise ValidationError('备忘来源无效')
   try:stamp=datetime.fromisoformat(source['at'])
   except ValueError:raise ValidationError('备忘时间无效') from None
   if stamp.utcoffset() is None or not source['title'] or len(source['title'])>120 or len(source['content'])>10000:
    raise ValidationError('备忘来源无效')
   out['memo_source']={k:source[k] for k in ('title','content','at')}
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
   clean.append(dict(text=note['text'],at=note['at'],**note_details(note)))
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
  if row.get('related') is not None:raise ValidationError('迁入后请在工作台内选择关联业务')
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
  if isinstance(row.get('targets',[]),list) and isinstance(row.get('received'),dict):
   if any(key not in row.get('targets',[]) for key in row['received']):
    raise ValidationError('已有收件时间，请明确映射其科室')
  if row.get('kind')=='memos' or not row.get('date'):raise ValidationError('旧办公记录请核对原模块和日期')
  normalized=self.normalize(row,departments)
  if any(note.get('file_ids') for note in normalized['notes']):
   raise ValidationError('旧办公迁入不含附件，请核对进展中的附件关联')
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
  fields.update(work_fields(item))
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
    department_date=now[:10]
    departments=self.store.snapshot(c,department_date)['departments']
   rows=self.rows(c);lookup={r['id']:r for r in rows}
   work_item_version = office_workflow_version(c)
   created_id = deleted_id = None
   if action in CHECKLIST_ACTIONS:
    identifier=body.get('id')
    if not isinstance(identifier,str) or identifier not in lookup:raise ValidationError('记录不存在，请刷新')
    row=lookup[identifier]
    previous=dict(row)
    row['checklist']=updated_checklist(row,body,now)
    self.validate_links(c,now[:10],row,previous)
   elif action=='note':
    previous=lookup.get(body.get('id'))
    if not previous:raise ValidationError('记录不存在，请刷新')
    row=self.normalize(previous,departments,include_receipts=False)
    text=body.get('text','')
    if not isinstance(text,str) or not 1<=len(text.strip())<=2000:raise ValidationError('备注须为1–2000字')
    if 'follow_up' in body:
     row.pop('follow_up',None)
     row.update(work_fields({'follow_up':body['follow_up']}))
    flags={}
    if 'note_kind' in body:flags['kind']=body['note_kind']
    if 'highlight' in body:flags['highlight']=body['highlight']
    row['notes'].append(dict(text=text.strip(),at=now,**note_details(flags)))
    if len(row['notes'])>2000:raise ValidationError('备注已达2000条，请先归档事项')
   elif action in ('work-save','memo-save','memo-convert'):
    if not work_item_version:raise Conflict('请先完成工作事项数据迁移')
    item=body.get('item')
    if not isinstance(item,dict):raise ValidationError('办公记录格式无效')
    if action=='memo-convert':
     previous=lookup.get(body.get('id'))
     if not previous or previous['kind']!='memos':raise ValidationError('请选择尚未转为工作的备忘')
     fields={key:previous[key] for key in (*WORK_FIELDS,'title','content','priority','owner','department','dept') if key in previous}
     row=self.normalize_work_item(dict(fields,**item),departments)
     row.update(id=previous['id'],memo_source=dict(title=previous['title'],content=previous['content'],
                at=previous['memo_source']['at']),notes=previous['notes'],checklist=previous.get('checklist',[]))
     self.validate_links(c,now[:10],row,previous)
     created_id=row['id']
     lookup[created_id]=row;rows=list(lookup.values())
    else:
     row=self.normalize_work_item(item,departments)
     row['id']='O-'+str(uuid.uuid4())
     if action=='memo-save':
      row.update(kind='memos',date='',memo_source=dict(title=row['title'],content=row['content'],at=now))
     else:created_id=row['id']
     self.validate_links(c,now[:10],row,{})
     rows.append(row)
   elif action=='save':
    item=body.get('item')
    if not isinstance(item,dict):raise ValidationError('办公记录格式无效')
    previous=lookup.get(item.get('id'),{})
    item=dict(item)
    item.pop('memo_source',None)
    if 'memo_source' in previous:item['memo_source']=previous['memo_source']
    if (item.get('kind')=='memos')!=(previous.get('kind')=='memos'):
     raise ValidationError('请使用备忘转工作入口')
    if item.get('kind')=='memos':item.update(status='待处理',date='')
    for key in WORK_FIELDS:
     if key in previous and key not in item:item[key]=previous[key]
    row=self.normalize(item,departments,include_receipts=False)
    if row['id'] and row['id'] not in lookup:raise ValidationError('记录不存在，请刷新')
    self.validate_links(c,now[:10],row,previous)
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
   if action in ('work-save','memo-save'):
    c.execute('INSERT INTO office_items VALUES(?,?)',(row['id'],json.dumps(row,ensure_ascii=False)))
   elif action in CHECKLIST_ACTIONS or action=='memo-convert':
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
   if action in ('work-save','memo-save','memo-convert'):response['item_id']=row['id']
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


class Training:
    """Current-state training ledgers. A task owns its sessions and immutable result history."""
    DEFAULTS = dict(kind='task', title='', department='', source='常规培训', owner='', period='', audience='',
                    notice_id='', start='', end='', finished='', report_required=False, report_due='',
                    reported='', issues='', follow_up='', report='', events=0, visits=0,
                    expected=[], subjects=[], exceptions={}, materials=[], session_materials=[])
    SESSION = dict(label='', planned='', date='', count=None, people=[], coverage='', makeup=False)
    SOURCES = ('常规培训','周期培训','上级任务','领导交办','专科培训','业务学习','其他')

    def __init__(self, store):
        self.store = store

    @staticmethod
    def _text(value, label, limit=160, required=False):
        if (not isinstance(value,str) or len(value)>limit or required and not value.strip()
                or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]',value)):
            raise ValidationError(f'请核对{label}，最多 {limit} 字')
        return value.strip()

    @staticmethod
    def _date(value, label, required=False):
        if not required and value=='':return
        if not value or iso(value)!=value:
            raise ValidationError(f'请核对{label}日期')

    @staticmethod
    def _count(value, label):
        if type(value) is not int or not 0 <= value <= 10000000:
            raise ValidationError(f'{label}须为非负整数')

    @staticmethod
    def _list(values, label, options=None):
        if (not isinstance(values,list) or any(not isinstance(v,str) or not v.strip() or v!=v.strip()
                or (options is not None and v not in options) for v in values) or len(set(values))!=len(values)):
            raise ValidationError(f'{label}存在重复、空白或无效记录')
        return set(values)

    @staticmethod
    def _timestamp(value):
        if not isinstance(value,str) or datetime.fromisoformat(value).utcoffset() is None:
            raise ValidationError('培训保存时间无效或缺少时区')

    def _validate(self, row, context):
        if set(row) != set(self.DEFAULTS) | {'id','created','updated','sessions','reviews','attempts'}:
            raise ValidationError('培训任务字段不完整')
        if row['kind'] not in ('task','department') or row['source'] not in self.SOURCES:
            raise ValidationError('请核对培训类别和来源')
        self._text(row['id'],'任务编号',64,True)
        self._text(row['title'],'培训主题',160,True)
        self._timestamp(row['created'])
        self._timestamp(row['updated'])
        if row['department'] not in context['departments']:
            raise ValidationError('请选择组织科室')
        for key in ('owner','period','audience','notice_id','issues','follow_up','report'):
            self._text(row[key],'任务信息',50000 if key=='report' else 2000)
        aggregate = row['kind']=='department'
        for key in ('start','end','finished','report_due','reported'):
            self._date(row[key],'培训或报送',aggregate and key in ('start','end'))
        if row['start'] and row['end'] and row['start']>row['end']:
            raise ValidationError('结束日期不能早于开始日期')
        if type(row['report_required']) is not bool or not row['report_required'] and (row['report_due'] or row['reported']):
            raise ValidationError('请确认是否需要总结报送')
        self._count(row['events'],'汇总场次')
        self._count(row['visits'],'汇总人次')
        if (not aggregate and row['events']) or (not row['events'] and row['visits']):
            raise ValidationError('请核对科室汇总场次和人次')
        expected = self._list(row['expected'],'应到名单',context['people'])
        for key in ('subjects','materials','session_materials'):
            names = self._list(row[key],'考核项目或材料名称')
            if len(names)>30:raise ValidationError('考核或材料清单每类最多 30 项')
            for name in names:self._text(name,'项目名称',60,True)
        subjects = set(row['subjects'])
        if not isinstance(row['exceptions'],dict) or not set(row['exceptions']) <= expected:
            raise ValidationError('个别应考要求须对应应到名单中的人员')
        for values in row['exceptions'].values():
            self._list(values,'个人应考项目',subjects)
        reviews = row['reviews']
        if not isinstance(reviews,dict) or not set(reviews)<=expected or any(v not in ('请假','需补训') for v in reviews.values()):
            raise ValidationError('请核对待补训或请假名单')
        self._validate_sessions(row,context,expected)

    def _validate_sessions(self, row, context, expected):
        if not isinstance(row['sessions'],list) or not isinstance(row['attempts'],list):
            raise ValidationError('培训场次或成绩无效')
        seen, names, first = set(), set(), {}
        aggregate = row['kind']=='department'
        included_events = included_visits = 0
        for session in row['sessions']:
            if not isinstance(session,dict) or set(session)!=set(self.SESSION)|{'id'}:
                raise ValidationError('场次资料无效')
            sid = self._text(session['id'],'场次编号',64,True)
            self._text(session['label'],'场次名称')
            self._date(session['planned'],'计划')
            self._date(session['date'],'实际培训',not session['planned'])
            when = session['date'] or session['planned']
            key = (when,session['label'].strip())
            if sid in seen or key in names:
                raise ValidationError('同一天已有该场次，请核对原记录或填写不同批次名称')
            seen.add(sid)
            names.add(key)
            people = self._list(session['people'],'实到名单',context['people'])
            self._count(session['count'],'实到人数')
            if type(session['makeup']) is not bool or len(people)>session['count']:
                raise ValidationError('实到人数不能少于已录名单人数')
            if not session['date'] and session['count']:
                raise ValidationError('填写实到人数前请先填写实际日期')
            if aggregate:
                if not row['start']<=when<=row['end'] or session['coverage'] not in ('已含','未含','待核'):
                    raise ValidationError('请核对科室汇总期间和该场次是否已计入')
                if session['coverage']=='已含' and session['date']:
                    included_events += 1
                    included_visits += session['count']
            elif session['coverage']:
                raise ValidationError('只有科室汇总需要核对是否已含')
            if session['coverage']!='待核':
                for person in people:
                    first[person] = min(first.get(person,when),when)
        if included_events>row['events'] or included_visits>row['visits'] or (
                included_events==row['events'] and included_visits!=row['visits']):
            raise ValidationError('已含明细与汇总场次或人次不符，请核对后保存')
        for attempt in row['attempts']:
            if not isinstance(attempt,dict) or set(attempt)!={'person','subject','result','score','date','created'}:
                raise ValidationError('考核记录字段无效')
            person = attempt['person']
            self._timestamp(attempt['created'])
            self._date(attempt['date'],'考核',True)
            if (person not in first or expected and person not in expected or first[person]>attempt['date']
                    or attempt['subject'] not in row['exceptions'].get(person,row['subjects'])):
                raise ValidationError('请核对应考项目、参训名单和考核日期。已有成绩须保留对应场次与人员')
            if attempt['result'] not in ('合格','未合格'):
                raise ValidationError('请填写考核结果')
            score = self._text(attempt['score'],'分数',20)
            if score and not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',score):
                raise ValidationError('分数请填写非负数字，未评分可留空')

    @staticmethod
    def _tasks(c):
        from .migrations import training_version
        if not training_version(c):return {}
        rows = {}
        for identifier, payload in c.execute('SELECT id,payload FROM training_tasks ORDER BY rowid DESC'):
            row = json.loads(payload)
            if not isinstance(row,dict) or row.get('id')!=identifier or identifier in rows:
                raise ValidationError('培训编号与存储记录不一致')
            rows[identifier] = row
        return rows

    def read(self):
        from .attachments import Attachments, TRAINING_FIELDS
        from .metrics import training_metrics
        from .migrations import training_version
        with self.store.connect() as c:
            c.execute('BEGIN')
            enabled = bool(training_version(c))
            today = self.store.timestamp()[:10]
            context = self.store.snapshot(c,today,entities=('departments','people'))
            people = [dict(id=r['id'], name=r['name'], employee_no=r.get('employee_no',''),status=r['status'],
                           department=r.get('department',''),category=r.get('category',''))
                      for r in context['people'].values()]
            departments = [dict(id=r['id'],name=r['name'],status=r['status']) for r in context['departments'].values()]
            tasks = self._tasks(c)
            linked = {r['notice_id'] for r in tasks.values() if r['notice_id']}
            notices = []
            originals = {}
            if linked:
                for f in Attachments(self.store).rows(c):
                    if f['item'] in linked:
                        originals.setdefault(f['item'],[]).append({k:f[k] for k in ('id','name','reported')})
            for row in Office(self.store).rows(c):
                if row['kind']=='memos':continue
                ref = dict(id=row['id'],title=row['title'])
                if row['id'] in linked:
                    owners,depts = work_links(row)
                    ref.update(owners=sorted(owners),departments=sorted(depts),files=originals.get(row['id'],[]))
                notices.append(ref)
            files = []
            grouped = {}
            if enabled:
                files = [dict(f) for f in c.execute('SELECT '+TRAINING_FIELDS+' FROM training_files ORDER BY rowid')]
                for f in files:grouped.setdefault(f['item'],[]).append(f)
            items = [dict(row,stats=training_metrics(row,grouped.get(row['id'],[]))) for row in tasks.values()]
            return dict(items=items,files=files,departments=departments,people=people,notices=notices,
                        sources=self.SOURCES,enabled=enabled,today=today,revision=self.store.revision(c))

    def summary(self, start, end, department=''):
        from .metrics import training_period
        self._date(start,'开始',True)
        self._date(end,'结束',True)
        if start>end:raise ValidationError('结束日期不能早于开始日期')
        with self.store.connect() as c:
            c.execute('BEGIN')
            rows = [r for r in self._tasks(c).values() if not department or r['department']==department]
            return dict(training_period(rows,start,end),revision=self.store.revision(c))

    def file(self, identifier):
        from .migrations import training_version
        with self.store.connect() as c:
            if training_version(c):
                file = c.execute('SELECT * FROM training_files WHERE id=?',(identifier,)).fetchone()
                if file:return dict(file)
        raise ValidationError('培训附件不存在')

    def _check_material(self, task, session, slot):
        self._text(slot,'资料类别',60,True)
        if not isinstance(session,str) or session and not any(s['id']==session for s in task['sessions']):
            raise ValidationError('培训资料所属场次不存在')

    def _upload(self,c,task,body,now):
        from .attachments import Attachments, TRAINING_FIELDS
        slot, session = body.get('slot',''), body.get('session','')
        self._check_material(task,session,slot)
        meta,content = Attachments(self.store).prepare_upload(body,now,{task['id']:task})
        meta.update(slot=slot,session=session)
        c.execute('INSERT INTO training_files VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  tuple(meta[k] for k in TRAINING_FIELDS.split(','))+(content,))
        return meta['id']

    @staticmethod
    def _check_periods(rows):
        groups = {}
        for row in rows:
            if row['kind']=='department':
                groups.setdefault((row['department'],row['source']),[]).append((row['start'],row['end']))
        for periods in groups.values():
            periods.sort()
            if any(previous[1]>=current[0] for previous,current in zip(periods,periods[1:])):
                raise ValidationError('该科室同类汇总期间重叠，请核对原台账，避免重复累计')

    def validate_stored(self,c,*,files=True):
        from .attachments import Attachments,TRAINING_FIELDS
        from .migrations import training_version
        if not training_version(c):return
        context = {key:{r[0] for r in c.execute('SELECT DISTINCT id FROM versions WHERE entity=?',(key,))}
                   for key in ('people','departments')}
        tasks = self._tasks(c)
        for task in tasks.values():self._validate(task,context)
        self._check_periods(tasks.values())
        if not files:return
        attachments = Attachments(self.store)
        seen = set()
        for row in c.execute('SELECT '+TRAINING_FIELDS+',content FROM training_files'):
            meta = dict(row)
            content = meta.pop('content')
            self._text(meta['id'],'资料编号',64,True)
            if meta['id'] in seen or meta['department']!='' or type(meta['size']) is not int:
                raise ValidationError('培训资料编号、归属或大小无效')
            seen.add(meta['id'])
            self._timestamp(meta['uploaded'])
            attachments.validate(meta,content,tasks)
            self._check_material(tasks[meta['item']],meta['session'],meta['slot'])

    def change(self, body, *, folder=None):
        from .migrations import start_training, training_version
        revision = body.get('revision')
        if type(revision) is not int or revision<0:raise ValidationError('修订号无效')
        with self.store.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if revision!=self.store.revision(c):raise Conflict('培训资料已变化，请刷新后重试')
            if training_version(c):
                return self._write(c,body)
            if body.get('action')!='task' or body.get('id'):
                raise ValidationError('请先建立培训任务或科室汇总')
            self._write(c,body,preview=True)
        return start_training(self.store,revision,lambda conn:self._write(conn,body),folder=folder)

    def _session(self,row,entry):
        if not isinstance(entry,dict):raise ValidationError('请核对场次资料')
        sid = entry.get('id','')
        if set(entry)-self.SESSION.keys()-{'id'} or not isinstance(sid,str):
            raise ValidationError('请核对场次字段')
        existing = next((s for s in row['sessions'] if s['id']==sid),None)
        if sid and not existing:raise ValidationError('培训场次不存在')
        session = dict(existing or self.SESSION)
        session.update(entry)
        if not sid:session['id'] = str(uuid.uuid4())
        if not isinstance(session['people'],list):
            raise ValidationError('请核对签到名单')
        if session['count'] is None:
            if session['date'] and not session['people']:raise ValidationError('请填写实到人数或签到名单')
            session['count'] = len(session['people'])
        if row['kind']=='department' and not session['coverage']:session['coverage']='待核'
        if existing:existing.update(session)
        else:row['sessions'].append(session)
        return session['id']

    def _write(self,c,body,preview=False):
        action, identifier = body.get('action'), body.get('id','')
        rows = self._tasks(c)
        now = self.store.timestamp()
        entry = body.get('entry',{})
        if not isinstance(entry,dict) or not isinstance(identifier,str):
            raise ValidationError('培训内容无效')
        if not identifier and action=='task':
            identifier = 'T-'+str(uuid.uuid4())
            row = dict(self.DEFAULTS,id=identifier,created=now,updated=now,sessions=[],attempts=[],reviews={})
        else:
            row = rows.get(identifier)
            if not row:raise ValidationError('培训任务不存在，请刷新')
        saved = {}
        if action=='task':
            if not entry or set(entry)-self.DEFAULTS.keys() or identifier in rows and entry.get('kind',row['kind'])!=row['kind']:
                raise ValidationError('请核对培训资料类型及字段')
            if entry.get('notice_id') and entry['notice_id']!=row['notice_id']:
                if not any(n['id']==entry['notice_id'] and n['kind']!='memos' for n in Office(self.store).rows(c)):
                    raise ValidationError('关联的办公事项不存在')
            row.update(entry)
            if 'expected' in entry:
                remaining=self._list(row['expected'],'应到名单')
                row['reviews']={person:value for person,value in row['reviews'].items() if person in remaining}
            if 'first_session' in body:
                if identifier in rows or row['kind']!='task':
                    raise ValidationError('只有新建培训任务时可以同时登记首场')
                saved['session_id']=self._session(row,body['first_session'])
        elif action=='session':
            saved['session_id']=self._session(row,entry)
        elif action=='assess':
            attempts = body.get('attempts')
            if not isinstance(attempts,list) or not attempts:raise ValidationError('请至少填写一项考核结果')
            seen = set()
            for attempt in attempts:
                if not isinstance(attempt,dict) or 'created' in attempt:
                    raise ValidationError('考核记录无效')
                key = (attempt.get('person'),attempt.get('subject'))
                if key in seen:raise ValidationError('同批存在重复的人员和考核项目')
                seen.add(key)
                row['attempts'].append(dict({'score':''},**attempt,created=now))
        elif action=='review':
            row['reviews']=body.get('reviews')
        elif action=='upload':
            saved['file_id']=self._upload(c,row,body,now)
        else:
            raise ValidationError('培训操作无效')
        row['updated']=now
        context = self.store.snapshot(c,now[:10],entities=('departments','people'))
        self._validate(row,context)
        rows[identifier]=row
        self._check_periods(rows.values())
        if preview:return
        c.execute('''INSERT INTO training_tasks(id,payload) VALUES(?,?)
                     ON CONFLICT(id) DO UPDATE SET payload=excluded.payload''',
                  (identifier,json.dumps(row,ensure_ascii=False)))
        c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                  (now,'业务培训',json.dumps(dict(action=action,id=identifier,**saved))))
        return dict(id=identifier,revision=self.store.revision(c),**saved)


class Consultations:
    """One coordinated event, with invitations attached to the event rather than each case."""
    KINDS = ('MDT','外请来院','本院外出')
    DEFAULTS = dict(kind='MDT',department='',planned='',time='',location='',serial='',status='待确认',
                    actual='',archived='',invited=[],notified=[],attended=[],people=[],cases=[],partners=[],doctors=[])
    PARTNER = dict(hospital='',experts='',approval='待审批',method='',reference='',notice='')
    DOCTOR = dict(person='',returned='',department_report='',office_report='')
    _list = staticmethod(Training._list)
    _date = staticmethod(Training._date)

    def __init__(self, store):
        self.store = store

    @staticmethod
    def _text(value, label, limit=100, required=False):
        if (not isinstance(value,str) or value!=value.strip() or len(value)>limit or required and not value
                or re.search(r'[\x00-\x1f\x7f\ud800-\udfff]',value)):
            raise ValidationError(f'请核对{label}，最多 {limit} 字')

    @staticmethod
    def _stamp(value):
        if not isinstance(value,str) or datetime.fromisoformat(value).utcoffset() is None:
            raise ValidationError('会诊时间戳无效')

    @staticmethod
    def _entries(entries, label, fields, limit):
        if (not isinstance(entries,list) or len(entries)>limit or
                any(not isinstance(e,dict) or set(e)!=fields for e in entries)):
            raise ValidationError(f'请核对{label}字段与条数')

    @staticmethod
    def _events(c):
        if not table_exists(c,'consultation_events'):return {}
        rows = {}
        for key, payload in c.execute('SELECT id,payload FROM consultation_events ORDER BY rowid'):
            row = json.loads(payload)
            if not isinstance(row,dict) or key in rows or row.get('id')!=key:
                raise ValidationError('会诊记录编号无效或重复')
            rows[key]=row
        return rows

    @staticmethod
    def _context(c):
        return {key:{r[0] for r in c.execute('SELECT DISTINCT id FROM versions WHERE entity=?',(key,))}
                for key in ('people','departments')}

    def _validate(self, row, context):
        if set(row)!=set(self.DEFAULTS)|{'id','created','updated','changes'}:
            raise ValidationError('会诊资料字段不完整')
        self._text(row['id'],'会诊编号',64,True)
        for key in ('created','updated'):self._stamp(row[key])
        if row['kind'] not in self.KINDS or row['status'] not in ('待确认','已举行','已取消'):
            raise ValidationError('请核对会诊类型和举行情况')
        if not isinstance(row['department'],str) or row['department'] not in context['departments']:
            raise ValidationError('请选择本院申请或经办科室')
        held = row['status']=='已举行'
        self._date(row['planned'],'安排',True)
        self._date(row['actual'],'实际举行',held)
        self._date(row['archived'],'归档')
        if row['time']!='' and (not isinstance(row['time'],str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',row['time'])):
            raise ValidationError('会诊时刻无效')
        self._text(row['location'],'会诊地点')
        self._text(row['serial'],'经办编号',64)
        self._entries(row['changes'],'改期记录',{'planned','time','changed'},1000)
        for old in row['changes']:
            self._date(old['planned'],'原安排',True)
            self._stamp(old['changed'])
            self._text(old['time'],'原时刻',5)
        invited = self._list(row['invited'],'拟邀科室',context['departments'])
        self._list(row['notified'],'已通知科室',invited)
        self._list(row['attended'],'实到科室',context['departments'])
        self._list(row['people'],'实到人员',context['people'])
        if not held and (row['actual'] or row['attended'] or row['people']):
            raise ValidationError('只有已举行的会诊可登记实际日期和实到名单')
        if held and row['archived'] and row['archived']<row['actual']:
            raise ValidationError('归档不能早于实际举行日期')
        self._entries(row['cases'],'申请单',{'number','discussed'},500)
        numbers = set()
        for case in row['cases']:
            self._text(case['number'],'申请单编号',64,True)
            if case['number'] in numbers:raise ValidationError('同一场的申请单编号不能重复')
            numbers.add(case['number'])
            if type(case['discussed']) is not bool or case['discussed'] and not held:
                raise ValidationError('请核对实际讨论情况')
        if row['kind']!='MDT' and numbers:raise ValidationError('仅 MDT 逐例登记申请单')
        if row['kind']=='MDT' and held and not any(v['discussed'] for v in row['cases']):
            raise ValidationError('已举行的 MDT 请至少确认一张实际讨论的申请单')
        self._entries(row['partners'],'会诊医院',set(self.PARTNER)|{'id'},50)
        if row['kind']!='MDT' and not row['partners']:raise ValidationError('请填写对方医院')
        hospitals, keys = set(), set()
        for partner in row['partners']:
            self._text(partner['id'],'院际记录编号',64,True)
            self._text(partner['hospital'],'对方医院',100,True)
            if partner['hospital'] in hospitals or partner['id'] in keys:
                raise ValidationError('同一家医院在本场仅登记一次')
            hospitals.add(partner['hospital'])
            keys.add(partner['id'])
            self._text(partner['experts'],'来院医师',200)
            self._text(partner['reference'],'存放位置或流程编号',100)
            if partner['method'] not in ('','纸质','钉钉') or partner['approval'] not in ('待审批','已通过','未通过'):
                raise ValidationError('请核对审批途径及结果')
            if partner['reference'] and not partner['method']:
                raise ValidationError('请先选择审批途径')
            self._date(partner['notice'],'通报')
            if partner['notice'] and (not held or partner['notice']<row['actual']):
                raise ValidationError('请核对会后通报日期')
        self._entries(row['doctors'],'外出医师',set(self.DOCTOR),200)
        if row['kind']=='本院外出':
            if len(hospitals)!=1 or not row['doctors']:
                raise ValidationError('外出会诊须选择一家邀请医院和派出医师')
        elif row['doctors']:raise ValidationError('仅本院外出会诊可记返院报告')
        self._list([d['person'] for d in row['doctors']],'外出医师',context['people'])
        for doctor in row['doctors']:
            returned = doctor['returned']
            self._date(returned,'返院')
            if returned and (not held or returned<row['actual']):raise ValidationError('请核对实际返院日期')
            for field in ('department_report','office_report'):
                report = doctor[field]
                self._date(report,'报告')
                if report and (not returned or report<returned):raise ValidationError('报告不能早于实际返院日期')

    def read(self, month=''):
        from .attachments import ConsultationArchive
        from .metrics import consultation_month, consultation_status
        from .migrations import consultation_version
        today = self.store.timestamp()[:10]
        month = month or today[:7]
        if not isinstance(month,str) or iso(month+'-01')!=month+'-01':raise ValidationError('请选择有效月份')
        with self.store.connect() as c:
            c.execute('BEGIN')
            enabled = bool(consultation_version(c))
            data = self.store.snapshot(c,today,entities=('people','departments'))
            staff = [dict(id=p['id'],name=p['name'],employee_no=p.get('employee_no',''),status=p['status'],
                          category=p['category'],department=p.get('department','')) for p in data['people'].values()]
            departments = [dict(id=d['id'],name=d['name'],status=d['status']) for d in data['departments'].values()]
            files = {}
            if enabled:
                access = {}
                for key,at,action in c.execute('SELECT file,accessed,action FROM consultation_access ORDER BY rowid DESC'):
                    access.setdefault(key,[]).append(dict(at=at,action=action))
                for f in c.execute('SELECT '+ConsultationArchive.FIELDS+' FROM consultation_files ORDER BY rowid'):
                    files.setdefault(f['item'],[]).append(dict(f,access=access.get(f['id'],[])))
            items = []
            for row in self._events(c).values():
                originals = files.get(row['id'],[])
                items.append(dict(row,files=originals,**consultation_status(row,originals)))
            items.sort(key=lambda row:(row['actual'] or row['planned'],row['time'],row['updated']),reverse=True)
            return dict(items=items,revision=self.store.revision(c),today=today,enabled=enabled,people=staff,
                        departments=departments,summary=consultation_month(items,month),
                        archive=dict(available=ConsultationArchive.available(),
                                     configured=bool(enabled and ConsultationArchive.wrapped(c))))

    def validate_stored(self, c):
        from .migrations import consultation_version
        if not consultation_version(c):return
        events = self._events(c)
        context = self._context(c)
        for event in events.values():self._validate(event,context)
        from .attachments import ConsultationArchive
        ConsultationArchive.validate_stored(c,events)

    def file(self,body):
        from .attachments import ConsultationArchive
        from .migrations import consultation_version
        with self.store.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if not consultation_version(c):raise ValidationError('未登记会诊原档')
            return ConsultationArchive.open_file(c,body,self.store.timestamp())

    def _prepare(self,c,body):
        identifier, entry = body.get('id',''), body.get('entry')
        if (not isinstance(identifier,str) or not isinstance(entry,dict) or not entry
                or set(entry)-self.DEFAULTS.keys() or set(body)-{'action','revision','id','entry'}):
            raise ValidationError('请核对会诊资料字段')
        now = self.store.timestamp()
        if identifier:
            old = self._events(c).get(identifier)
            if not old:raise ValidationError('找不到会诊记录，请刷新')
            if entry.get('kind',old['kind'])!=old['kind']:raise ValidationError('不能改变会诊记录类型')
        else:
            old = dict(self.DEFAULTS,id='C-'+str(uuid.uuid4()),created=now,changes=[])
        row = dict(old,**entry,updated=now)
        if identifier and (row['planned'],row['time'])!=(old['planned'],old['time']):
            row['changes'] = old['changes']+[dict(planned=old['planned'],time=old['time'],changed=now)]
        if 'partners' in entry:
            partners = {p['id']:p for p in old['partners']}
            entries = entry['partners']
            if not isinstance(entries,list):raise ValidationError('请核对医院列表')
            row['partners'] = []
            for e in entries:
                if not isinstance(e,dict):raise ValidationError('请核对医院资料')
                key = e.get('id','')
                if not isinstance(key,str) or key and key not in partners:
                    raise ValidationError('请核对医院所属场次')
                row['partners'].append(dict(self.PARTNER|e,id=key or str(uuid.uuid4())))
        if 'doctors' in entry:
            if not isinstance(entry['doctors'],list) or any(not isinstance(d,dict) for d in entry['doctors']):
                raise ValidationError('请核对外出医师')
            row['doctors'] = [self.DOCTOR|d for d in entry['doctors']]
        self._validate(row,self._context(c))
        if row['doctors']:
            day = row['actual'] or row['planned']
            # Keep previous appointments readable after a transfer or retirement.
            prior = {d['person'] for d in old['doctors']} if day==(old['actual'] or old['planned']) else set()
            added = {d['person'] for d in row['doctors']}-prior
            if added:
                staff = self.store.snapshot(c,day,entities=('people',))['people']
                if any(staff.get(person,{}).get('category')!='医生' for person in added):
                    raise ValidationError('请选择会诊日期已建档的本院医师')
        if identifier and 'partners' in entry:
            bound = {r[0] for r in c.execute('SELECT DISTINCT partner FROM consultation_files WHERE item=?',(identifier,))}
            current = {p['id']:p['hospital'] for p in row['partners']}
            if any(current.get(k)!=partners[k]['hospital'] for k in bound):
                raise ValidationError('已有原档的医院不能移除或换名，请保留原归属')
        return row

    def change(self, body, *, folder=None):
        from .migrations import consultation_version, start_consultations
        if not isinstance(body,dict) or type(body.get('revision')) is not int or body['revision']<0:
            raise ValidationError('会诊修订号无效')
        revision = body['revision']
        with self.store.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if self.store.revision(c)!=revision:raise Conflict('会诊资料已变化，请刷新后重试')
            enabled = consultation_version(c)
            if body.get('action')=='upload':
                from .attachments import ConsultationArchive
                event = self._events(c).get(body.get('id')) if enabled else None
                if not event:raise ValidationError('请先保存会诊记录')
                key = ConsultationArchive.upload(c,event,body,self.store.timestamp())
                return dict(id=event['id'],file=key,revision=self.store.revision(c))
            if body.get('action')!='save':raise ValidationError('会诊操作无效')
            event = self._prepare(c,body)

            def save(conn):
                conn.execute('''INSERT INTO consultation_events(id,payload) VALUES(?,?)
                                ON CONFLICT(id) DO UPDATE SET payload=excluded.payload''',
                             (event['id'],json.dumps(event,ensure_ascii=False)))
                conn.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                             (event['updated'],'会诊登记',json.dumps(dict(id=event['id']))))
                return dict(id=event['id'],revision=self.store.revision(conn))
            if enabled:return save(c)
        return start_consultations(self.store,revision,save,folder=folder)
