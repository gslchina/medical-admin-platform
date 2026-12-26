import io
import json
from datetime import date, datetime
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from .schema import SCHEMAS, UNASSIGNED, MOBILE, is_business_department
from .db import DuplicateRecord, ValidationError, iso
from .metrics import GRADE_LEVELS, medical_metrics

MAX_ROWS=5000

def building_key(ward):
    return ward.get('building_id', ward['building'])

def workbook(entity, rows, state, at, template=False):
    fields=SCHEMAS[entity]['fields']
    if entity=='contacts' and not template:
        fields=[dict(f,key='configured_status',label='联系人原设置') if f['key']=='status' else f for f in fields]
        fields+=[dict(key='status',label='查看日状态',kind='text'),dict(key='unavailable_reason',label='不可用原因',kind='text')]
    wb=Workbook(); ws=wb.active; ws.title=SCHEMAS[entity]['label']
    ws.append([f['label'] for f in fields])
    for row in ([] if template else rows):
        vals=[]
        for f in fields:
            v=row.get(f['key'],'')
            if f['kind']=='ref' and v:
                if entity=='people' and f['key']=='department' and v==UNASSIGNED:
                    vals.append('未定科');continue
                if entity in ('allocations','beds') and v==MOBILE:
                    vals.append('机动床位');continue
                obj=next((x for x in state[f['options']] if x['id']==v),{})
                v=obj.get('employee_no') if f['options']=='people' else obj.get('name','')
            vals.append(v)
        ws.append(vals)
    # Force strings to text: preserve leading zeroes and prevent formula injection.
    for row in ws:
        for cell in row:
            if isinstance(cell.value,str): cell.data_type='s'; cell.number_format='@'
    for cell in ws[1]:
        cell.fill=PatternFill('solid',fgColor='123E42'); cell.font=Font(color='FFFFFF',bold=True)
    for i,f in enumerate(fields,1):
        from openpyxl.utils import get_column_letter
        ws.column_dimensions[get_column_letter(i)].width=24
    ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
    guide=wb.create_sheet('填写说明')
    guide.append(['数据日期',at]); guide.append(['说明','一行一条记录；工号、床号、电话号码请按文本填写。空白默认不覆盖已有值。'])
    for f in fields:
        if entity=='contacts' and not template and f['key'] in ('status','unavailable_reason'):
            guide.append([f['label'],'按查看日计算，导入时忽略'])
            continue
        tip='必填' if f['required'] else '选填'
        if f['kind']=='ref':tip+='；填写工号' if f['options']=='people' else '；填写正式名称'
        if entity=='people' and f['key']=='department':tip+='；未定科人员明确填写“未定科”，其余科室须先建立'
        if entity=='people' and f['key']=='position':tip+='；可留空'
        if entity=='people' and f['key']=='qc_role':tip+='；仅在职或退休返聘医生，科主任及科室负责人不兼任。空白保留原值，撤销请在人员管理选择“无兼任”'
        if f['kind']=='select' or f['key']=='position':tip+='；'+ ' / '.join(f['options'])
        guide.append([f['label'],tip])
    if template:
        from openpyxl.worksheet.datavalidation import DataValidation
        for i,f in enumerate(fields,1):
            if f['kind']=='select' or f['key']=='position':
                dv=DataValidation(type='list',formula1='"'+','.join(f['options'])+'"',allow_blank=not f['required'])
                dv.errorTitle='选项不正确';dv.error='请选择下拉选项';dv.showErrorMessage=True
                ws.add_data_validation(dv)
                from openpyxl.utils import get_column_letter
                col=get_column_letter(i);dv.add(f'{col}2:{col}{MAX_ROWS+1}')
    stream=io.BytesIO();wb.save(stream);return stream.getvalue()

def _preview_ref(state, kind, value):
    if not value:
        return ''
    if kind=='departments' and value in (UNASSIGNED,MOBILE):
        return '未定科' if value==UNASSIGNED else '机动床位'
    target=state[kind].get(value)
    if not target:
        return value
    if kind=='people':
        return f"工号 {target['employee_no']} · {target['name']}"
    return target['name']

def _preview_name(entity, data, state):
    if entity=='people':
        return f"工号 {data['employee_no']} · {data['name']}"
    if entity=='beds':
        return f"{_preview_ref(state,'wards',data['ward'])} · 床号 {data['number']}"
    if entity=='allocations':
        return f"{_preview_ref(state,'wards',data['ward'])} · {_preview_ref(state,'departments',data['department'])}"
    if data.get('person'):
        person=_preview_ref(state,'people',data['person'])
        if entity=='contacts':
            return person if data['name']==state['people'][data['person']]['name'] else f"{data['name']} · 关联{person}"
        detail=data.get('kind') or _preview_ref(state,'departments',data['department'])
        return f"{person} · {detail} · {data['start']}"
    return data['name']

def _preview_diffs(entity, old, data, state):
    diffs=[]
    for field in SCHEMAS[entity]['fields']:
        key=field['key']
        before,after=(old or {}).get(key,''),data[key]
        if before==after:continue
        if field['kind']=='ref':
            before=_preview_ref(state,field['options'],before)
            after=_preview_ref(state,field['options'],after)
        diffs.append(dict(entity=entity,field=key,before=before,after=after))
    return diffs

def _locate_write_conflicts(entity, sources, errors, failure, at):
    """Explain rejected writes, without interpreting a database message or changing its verdict."""
    rejected = (failure.field, failure.value) if isinstance(failure, DuplicateRecord) and failure.entity==entity else None
    located = False
    for key, entries in sources.items():
        if len(entries)>1:
            rows = '、'.join(str(item['row']) for item in entries)
            label = '人员档案' if entity=='people' else '联系人'
            action = '重复新增' if key[0]=='employee_no' else '重复更新'
            message = f"{action}同一{label}（{entries[0]['name']}，{at} 生效）。请合并到一行后重新预检。"
        elif key==rejected and key[0]=='employee_no' and failure.effective>at:
            rows = entries[0]['row']
            message = f"工号 {key[1]} 在 {failure.effective} 已有档案，提前新增会重复建档，请核对生效日期"
        else:
            continue
        errors.append(dict(row=rows, message=message))
        located |= key==rejected
        for item in entries:item['status']='冲突'
    if failure and not located:
        errors.append(dict(row='整批', message=str(failure)))


def _check_new_contacts(store, state, at, sources, errors):
    if not sources:return
    # A new link persists into later snapshots. Only the last revision per contact and day counts.
    future={}
    with store.connect() as c:
        for day,payload in c.execute("""
            SELECT effective,payload FROM versions WHERE seq IN (
                SELECT MAX(seq) FROM versions WHERE entity='contacts' AND effective>?
                GROUP BY id,effective
            ) ORDER BY effective
        """,(iso(at),)):
            pid=json.loads(payload).get('person')
            if pid in sources:future.setdefault(pid,day)
    for pid,entries in sources.items():
        if len(entries)==1 and pid not in future:continue
        number=state['people'][pid]['employee_no']
        rows=entries[0]['row']
        if len(entries)>1:
            rows='、'.join(str(item['row']) for item in entries)
            errors.append(dict(row=rows,message=f"工号 {number} 重复新增联系人，请将该工号的资料合并到一行后重新预检"))
        if pid in future:
            errors.append(dict(row=rows,message=f"工号 {number} 在 {future[pid]} 已有联系人，提前新增会重复建档，请核对生效日期"))
        for item in entries:item['status']='冲突'

def _linked_phone_changes(store, state, at, sources, changes, errors):
    # Compare all supplied values, including an explicit copy of the old number.
    for pid,fields in sources.items():
        person=state['people'][pid]
        data=dict(person)
        for key,entries in fields.items():
            values={value for value,item in entries}
            if len(values)>1:
                rows='、'.join(str(item['row']) for value,item in entries)
                label='主号' if key=='phone' else '分机'
                errors.append(dict(row=rows,message=f"工号 {person['employee_no']} 的{label}不一致，请核对后重新预检"))
                for value,item in entries:
                    item['status']='冲突'
                    item.setdefault('conflicts',[]).append(f"{label}填入 {value}")
                continue
            data[key]=entries[0][0]
        if data==person:continue
        data=store.normalize('people',data)
        changes.append(dict(entity='people',id=pid,effective=at,data=data))
        for diff in _preview_diffs('people',person,data,state):
            for value,item in fields.get(diff['field'],[]):
                item['diffs'].append(diff)
                if item['status']=='无变化':item['status']='更新'

def preview(store, entity, raw, at, sheet=None):
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(x.file_size for x in z.infolist())>50*1024*1024: raise ValidationError('解压后的文件过大')
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=False)
    except ValidationError: raise
    except Exception as e: raise ValidationError('无法读取 Excel，请使用 .xlsx 文件') from e
    try:
        ws=wb[sheet] if sheet else wb.worksheets[0]
        if ws.max_row>MAX_ROWS+1: raise ValidationError('单次最多导入 5000 条')
        source=ws.iter_rows(values_only=True)
        heads=next(source,None)
        if not heads: raise ValidationError('工作表为空')
        fields=SCHEMAS[entity]['fields']; by_label={f['label']:f for f in fields}
        if entity=='departments':by_label['主任']=next(f for f in fields if f['key']=='director')
        if entity=='people':
            by_label['定科／所属科室']=next(f for f in fields if f['key']=='department')
            by_label['具体职称']=next(f for f in fields if f['key']=='title')
        if entity=='contacts':
            by_label['联系人／电话名称']=by_label['电话名称／个人姓名']
            by_label['联系人原设置']=by_label['状态']
        columns=[by_label.get(str(h).strip()) for h in heads]
        known=[f['key'] for f in columns if f]
        if len(set(known))!=len(known):raise ValidationError('存在重复表头，请每个字段只保留一列')
        if not any(columns): raise ValidationError('未识别表头，请下载模板后填写，表头须位于第一行')
        s=store.current(at)
        key={'people':'employee_no','departments':'name','wards':'name','beds':'number','contacts':'name','settings':'name','buildings':'name'}.get(entity)
        changes=[];errors=[];items=[];phone_sources={};new_contacts={};activity_seen={};write_sources={}
        for n,values in enumerate(source,2):
            if all(v is None or (isinstance(v,str) and not v.strip()) for v in values):continue
            try:
                incoming={};phones={}
                for f,v in zip(columns,values):
                    if not f or v is None or v=='':continue
                    if isinstance(v,str) and v.startswith('='):raise ValidationError('请将公式转换为值再导入')
                    if isinstance(v,(datetime,date)):v=v.date().isoformat() if isinstance(v,datetime) else v.isoformat()
                    if isinstance(v,float) and v.is_integer():v=int(v)
                    v=str(v).strip()
                    if not v:continue
                    if f['kind']=='ref':
                        if entity=='people' and f['key']=='department' and v=='未定科':
                            incoming[f['key']]=UNASSIGNED;continue
                        if entity in ('allocations','beds') and f['key']=='department' and v=='机动床位':
                            incoming[f['key']]=MOBILE;continue
                        target_key='employee_no' if f['options']=='people' else 'name'
                        matches=[r for r in s[f['options']].values() if r[target_key]==v]
                        if len(matches)!=1:raise ValidationError(f['label']+'未找到唯一对应记录：'+v+'；请先维护对应资料，并核对名称及生效日期')
                        v=matches[0]['id']
                    incoming[f['key']]=v
                if entity=='activities':
                    activity_key=tuple(incoming.get(k,'') for k in ('person','kind','start'))
                    matches=[r for r in s[entity].values() if tuple(r.get(k,'') for k in ('person','kind','start'))==activity_key]
                    if not matches and activity_key in activity_seen:matches=[activity_seen[activity_key]]
                elif entity=='beds':
                    matches=[r for r in s[entity].values() if r['number']==incoming.get('number')]
                    if incoming.get('ward'):
                        building=building_key(s['wards'][incoming['ward']])
                        matches=[r for r in matches if building_key(s['wards'][r['ward']])==building]
                    if len(matches)>1:
                        raise ValidationError('床号在多个楼幢存在，请填写病区以明确楼幢')
                elif entity=='allocations':
                    matches=[r for r in s[entity].values() if r['ward']==incoming.get('ward') and r['department']==incoming.get('department')]
                elif entity=='contacts' and incoming.get('person'):
                    person_id=incoming['person']
                    phones={k:incoming.pop(k) for k in ('phone','short_phone') if k in incoming}
                    matches=[r for r in s[entity].values() if r.get('person')==person_id]
                elif entity=='contacts':
                    matches=[r for r in s[entity].values() if r.get('name')==incoming.get('name') and (not incoming.get('department') or r.get('department')==incoming['department'])]
                else:
                    matches=[r for r in s[entity].values() if key and r.get(key)==incoming.get(key)]
                if len(matches)>1:raise ValidationError('名称对应多个记录，请在界面手动维护')
                old=matches[0] if matches else None
                data={f['key']:old.get(f['key'],'') for f in fields} if old else {}
                data.update(incoming)
                data=store.normalize(entity,data)
                diffs=_preview_diffs(entity,old,data,s)
                identical=old and not diffs
                if entity=='activities':
                    if old and not identical:raise ValidationError('同一人员、类型和开始日期存在不同记录，请在界面核对并手动维护，避免重复或覆盖')
                    activity_seen[activity_key]=data
                if not identical:changes.append(dict(entity=entity,id=old['id'] if old else None,effective=at,data=data))
                item=dict(row=n,status='无变化' if identical else ('更新' if old else '新增'),
                          name=_preview_name(entity,data,s),diffs=diffs)
                items.append(item)
                if not identical and (entity=='people' or (entity=='contacts' and old)):
                    identity = ('id',old['id']) if old else ('employee_no',data['employee_no'])
                    write_sources.setdefault(identity,[]).append(item)
                if entity=='contacts' and old is None and data['person']:
                    new_contacts.setdefault(data['person'],[]).append(item)
                for key_name,value in phones.items():
                    phone_sources.setdefault(data['person'],{}).setdefault(key_name,[]).append((value,item))
            except ValidationError as e:
                errors.append(dict(row=n,message=str(e)))
                items.append(dict(row=n,status='错误',name='',diffs=[]))
        _check_new_contacts(store,s,at,new_contacts,errors)
        _linked_phone_changes(store,s,at,phone_sources,changes,errors)
        failure = None
        if changes and not errors:
            try:store.apply(changes,dry_run=True)
            except ValidationError as e:failure=e
        if errors or failure:
            _locate_write_conflicts(entity, write_sources, errors, failure, at)
        return dict(changes=[] if errors else changes,items=items,errors=errors,sheet=ws.title,sheets=wb.sheetnames)
    finally:wb.close()

def report(view, kind, ids=None):
    wb=Workbook();ws=wb.active;ws.title={'departments':'科室汇总','rotating':'当前轮转人员'}.get(kind,'床位分配汇总')
    data=view['data'];names={k:{r['id']:r.get('name',r.get('number','')) for r in rows} for k,rows in data.items()}
    projection=view.get('medical_metrics')
    if projection is None:
        projection=medical_metrics(data,view['date'],view['bed_summary'])
    ws.append(['统计日期',view['date']])
    if kind=='rotating':
        ws.append(['工号','姓名','类别','当前轮转科室','当前阶段开始','当前阶段结束','职称','职务','电话','短号'])
        selected=None if ids is None else set(ids)
        stage_ids=projection['plans']['rotation_stage_by_person']
        stages={row['id']:row for row in data['rotations']}
        for p in data['people']:
            if p['id'] not in stage_ids or (selected is not None and p['id'] not in selected):continue
            stage=stages[stage_ids[p['id']]]
            ws.append([p['employee_no'],p['name'],p['category'],names['departments'].get(p['current_department'],''),stage['start'],stage['end'],p['title'],p['position'],p['phone'],p['short_phone']])
    elif kind=='departments':
        ws.cell(1,3,'一级科室含下级汇总，父子行不得重复相加')
        ws.append(['科室','类别','负责人','当前科室人数','其中轮转','开放床位','正高','副高','中级','初级','未定级','待补充','其中脱岗','目前在岗','到期待处理','科室层级','上级科室','直属人数','统计范围','其中退休返聘','脱岗分类（按人去重，分类不可相加）'])
        for d in data['departments']:
            if not is_business_department(d,data['departments']):continue
            group=projection['departments']['by_id'][d['id']]
            ws.append([
                d['name'],d['category'],names['people'].get(d['director'],''),
                group['members']['count'],group['rotating']['count'],group['beds']['count'],
                *(group['grades'][grade]['count'] for grade in (*GRADE_LEVELS,'待补充')),
                group['off_duty']['count'],group['on_duty']['count'],group['pending_rotation']['count'],
                '二级' if d.get('parent') else '一级',names['departments'].get(d.get('parent'),''),
                group['direct_members']['count'],'含下级汇总' if len(group['scope_ids'])>1 else '本科室',
                group['rehired']['count'],
                '；'.join(f"{kind} {stat['count']} 人" for kind,stat in group['off_duty_by_kind'].items() if stat['count']),
            ])
    else:
        ws.append(['病区','楼幢','楼层','科室','开放床位数','已录入明细','统计依据'])
        wards={r['id']:r for r in data['wards']}
        for r in projection['beds']['groups']:
            w=wards[r['ward']]
            ws.append([w['name'],w['building'],w['floor'],('机动床位' if r['department']==MOBILE else names['departments'][r['department']]),r['count'],r['detail'],r['mode']])
    for row in ws:
        for c in row:
            if isinstance(c.value,str):c.data_type='s'
    from openpyxl.utils import get_column_letter
    for i in range(1,ws.max_column+1):ws.column_dimensions[get_column_letter(i)].width=20
    ws.freeze_panes='A3'
    stream=io.BytesIO();wb.save(stream);return stream.getvalue()
