# Shared API/UI definitions: key, label, input type, required, options/reference.
def f(key, label, kind='text', required=False, options=None):
    return dict(key=key, label=label, kind=kind, required=required, options=options)

UNASSIGNED = '__unassigned__'

MOBILE = '__mobile__'

EMPLOYED_STATUSES = ('在职', '退休返聘')
QC_INSPECTOR = '科室质控员'

def is_employed(person):
    return person.get('status') in EMPLOYED_STATUSES

def is_qc_inspector(person):
    """Use the dated person record. The store checks department director links separately."""
    if person.get('qc_role') != QC_INSPECTOR or person.get('category') != '医生' or not is_employed(person):
        return False
    roles = (person.get('position') or '').replace('；', ';').split(';')
    return not any(role.strip() == '科主任' for role in roles)

def is_business_department(row, departments=None):
    if row.get('category') not in ('临床', '医技'):return False
    if departments is None:return True
    lookup=departments if isinstance(departments,dict) else {d['id']:d for d in departments}
    parent=row.get('parent');seen=set()
    while parent and parent not in seen:
        seen.add(parent);ancestor=lookup.get(parent)
        if not ancestor or ancestor.get('category')=='职能':return False
        parent=ancestor.get('parent')
    return True

def department_scope_ids(departments, department_id):
    """Resolve self and descendants from the supplied dated snapshot."""
    rows=list(departments.values()) if isinstance(departments,dict) else list(departments)
    scope={department_id}
    while True:
        expanded=scope|{d['id'] for d in rows if d.get('parent') in scope}
        if expanded==scope:return scope
        scope=expanded

def department_leader_scope_ids(departments, department_id):
    """Leader eligibility includes descendants and the immediate parent's direct staff."""
    lookup=departments if isinstance(departments,dict) else {d['id']:d for d in departments}
    scope=department_scope_ids(lookup,department_id)
    parent=lookup.get(department_id,{}).get('parent')
    if parent:scope.add(parent)
    return scope

SCHEMAS = {
 'buildings': dict(label='楼幢', fields=[f('name','楼幢名称',required=True),f('aliases','别称'),f('floors','地上楼层数','number',True),f('status','状态','select',True,['启用','停用']),f('notes','备注','textarea')]),
 'departments': dict(label='科室', fields=[f('name','科室名称',required=True),f('aliases','简称／别名'),f('parent','上级科室','ref',False,'departments'),f('category','类别','select',True,['临床','医技','职能']),f('director','负责人','ref',False,'people'),f('locations','楼幢楼层（每行一处，如 1号楼 / 3层）','textarea'),f('status','状态','select',True,['启用','停用']),f('notes','备注','textarea')]),
 'people': dict(label='人员', fields=[f('employee_no','工号',required=True),f('name','姓名',required=True),f('category','人员类别','select',True,['医生','医技']),f('department','所属科室','ref',True,'departments'),f('position','职务',options=['科主任','副主任','主任助理','组长','科员']),f('title','具体职称（聘）'),f('grade','职称级别','select',False,['正高','副高','中级','初级','未定级']),f('specialty','专业'),f('education','最高学历','select',False,['博士研究生','硕士研究生','本科','大专','其他']),f('college','本科院校'),f('masters_college','硕士院校'),f('status','在职状态','select',True,['在职','退休返聘','离职','退休']),f('phone','手机号'),f('short_phone','院内短号'),f('rotation_start','轮转开始日期','date'),f('rotation_end','计划结束日期','date'),f('completed_date','实际完成日期','date'),f('notes','备注','textarea'),f('qc_role','兼任身份','select',False,[QC_INSPECTOR])]),
 'activities': dict(label='人员安排', fields=[f('person','人员','ref',True,'people'),f('kind','类型','select',True,['请假','进修','培训','外派','其他']),f('start','开始日期','date',True),f('end','预计结束日期','date',True),f('destination','事项及去向',required=True),f('off_duty','是否脱岗','select',True,['脱岗','不脱岗']),f('returned','实际返回日期','date'),f('status','记录状态','select',True,['有效','取消']),f('notes','备注','textarea'),f('host_department','院内接收科室','ref',False,'departments'),f('support_task','支援任务')]),
 'wards': dict(label='病区', fields=[f('name','病区名称',required=True),f('aliases','别称'),f('building','楼幢',required=True),f('floor','楼层',required=True),f('count_mode','统计依据','select',True,['床位明细','数量台账']),f('status','状态','select',True,['启用','停用']),f('notes','备注','textarea')]),
 'allocations': dict(label='初始分配数量', fields=[f('ward','病区','ref',True,'wards'),f('department','科室','ref',True,'departments'),f('count','开放床位数','number',True),f('notes','备注','textarea')]),
 'beds': dict(label='床位', fields=[f('number','床号',required=True),f('ward','病区','ref',True,'wards'),f('room','房间号'),f('department','所属科室','ref',True,'departments'),f('notes','备注','textarea')]),
 'rotations': dict(label='轮转阶段', fields=[f('person','人员','ref',True,'people'),f('department','轮转科室','ref',True,'departments'),f('start','开始日期','date',True),f('end','结束日期','date',True),f('status','状态','select',True,['有效','取消']),f('notes','备注／调整原因','textarea')]),
 'contacts': dict(label='通讯录', fields=[f('name','电话名称／个人姓名',required=True),f('kind','类型','select',True,['个人','公用']),f('contact_name','联系人'),f('person','关联人员','ref',False,'people'),f('department','关联科室','ref',False,'departments'),f('group','其他部门／分组'),f('phone','手机号／固定电话'),f('short_phone','短号'),f('extra','其他号码及用途','textarea'),f('status','状态','select',True,['启用','停用']),f('notes','备注','textarea')]),
 'settings': dict(label='核定床位', fields=[f('name','名称',required=True),f('approved_beds','全院核定床位数','number',True),f('notes','备注','textarea')]),
}
