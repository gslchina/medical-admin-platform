import io
from datetime import date, datetime
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from .schema import SCHEMAS, UNASSIGNED, MOBILE, is_business_department
from .db import ValidationError
from .metrics import GRADE_LEVELS, medical_metrics

MAX_ROWS=5000

def building_key(ward):
    return ward.get('building_id', ward['building'])

def workbook(entity, rows, state, at, template=False):
    fields=SCHEMAS[entity]['fields']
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
        tip='必填' if f['required'] else '选填'
        if f['kind']=='ref':tip+='；填写工号' if f['options']=='people' else '；填写正式名称'
        if entity=='people' and f['key']=='department':tip+='；未定科人员明确填写“未定科”，其余科室须先建立'
        if entity=='people' and f['key']=='position':tip+='；可留空'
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
        if entity=='contacts':by_label['联系人／电话名称']=next(f for f in fields if f['key']=='name')
        columns=[by_label.get(str(h).strip()) for h in heads]
        known=[f['key'] for f in columns if f]
        if len(set(known))!=len(known):raise ValidationError('存在重复表头，请每个字段只保留一列')
        if not any(columns): raise ValidationError('未识别表头，请下载模板后填写，表头须位于第一行')
        s=store.current(at)
        key={'people':'employee_no','departments':'name','wards':'name','beds':'number','contacts':'name','settings':'name','buildings':'name'}.get(entity)
        changes=[];errors=[];items=[];person_changes={};activity_seen={}
        for n,values in enumerate(source,2):
            if all(v is None for v in values):continue
            try:
                incoming={}
                for f,v in zip(columns,values):
                    if not f or v is None or v=='':continue
                    if isinstance(v,str) and v.startswith('='):raise ValidationError('请将公式转换为值再导入')
                    if isinstance(v,(datetime,date)):v=v.date().isoformat() if isinstance(v,datetime) else v.isoformat()
                    if isinstance(v,float) and v.is_integer():v=int(v)
                    v=str(v).strip()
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
                    person=s['people'][person_id]
                    phones={k:incoming.pop(k) for k in ('phone','short_phone') if k in incoming}
                    if any(person[k]!=v for k,v in phones.items()):
                        existing_person=person_changes.get(person_id,dict(person))
                        existing_person.update(phones)
                        person_changes[person_id]=existing_person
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
                identical=old and all(old.get(f['key'],'')==data[f['key']] for f in fields)
                if entity=='activities':
                    if old and not identical:raise ValidationError('同一人员、类型和开始日期存在不同记录，请在界面核对并手动维护，避免重复或覆盖')
                    activity_seen[activity_key]=data
                if not identical:changes.append(dict(entity=entity,id=old['id'] if old else None,effective=at,data=data))
                items.append(dict(row=n,status='无变化' if identical else ('更新' if old else '新增'),name=data.get('name') or data.get('number') or str(n)))
            except ValidationError as e:errors.append(dict(row=n,message=str(e)))
        changes.extend(dict(entity='people',id=pid,effective=at,data=store.normalize('people',data)) for pid,data in person_changes.items())
        if changes and not errors:
            try:store.apply(changes,dry_run=True)
            except ValidationError as e:errors.append(dict(row='整批',message=str(e)))
        return dict(changes=changes,items=items,errors=errors,sheets=wb.sheetnames)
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
