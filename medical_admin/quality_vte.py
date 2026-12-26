"""Hospital VTE checklist for the medical office. One assessment per admission."""
from qc_portal import planning

BASIS = '昆山市康复医院VTE质控表'
RISK = {'low': '低危', 'high': '中高危', 'both': '低危和中高危', 'unknown': '风险未明确'}
CHECK = {'pass': '符合', 'fail': '不符合'}


def _field(key, label, group, text='', *, choices=CHECK, risks=(), reasons=()):
    return dict(key=key, label=label, group=group, text=text, risks=list(risks),
                reasons=list(reasons), choices={**choices, 'pending': '待核'})


FORM = dict(title='VTE 病历', basis=BASIS, hospital_vte=True, fields=[
    _field('risk', '住院期间实际经历的风险阶段', '风险阶段',
           '经历两种风险阶段时两组都查。风险未明确须说明原因，只核查两项评估。',
           choices=RISK, reasons=('unknown',)),
    _field('initial', '接受初始 VTE 风险评估', '评估'),
    _field('dynamic', 'VTE 多时点动态评估', '评估'),
    _field('basic', '基础预防措施实施', '低危阶段', risks=('low', 'both')),
    _field('bleeding', '接受出血风险评估', '中高危阶段', risks=('high', 'both')),
    _field('prevention', '规范预防措施实施', '中高危阶段', risks=('high', 'both')),
    _field('testing', '中高危患者 VTE 检查送检', '中高危阶段',
           '按院内指征核查，选不适用时须填写原因。', choices={**CHECK, 'na': '不适用'},
           risks=('high', 'both'), reasons=('na',)),
    _field('conclusion', '是否为缺陷病历', '人工判定', '结合各项检查和说明人工判定，交医务科审阅。',
           choices={'yes': '是', 'no': '否'}),
])


def _needs_reason(field, status):
    return status == 'fail' or status in field['reasons']


def progress(answers):
    risk = answers.get('risk', {}).get('status')
    checked = total = 0
    for field in FORM['fields']:
        if field['risks'] and risk not in field['risks']:
            continue
        total += 1
        answer = answers.get(field['key'], {})
        status = answer.get('status', 'pending')
        if status != 'pending' and (not _needs_reason(field, status) or answer.get('note')):
            checked += 1
    return checked, total


def validate(answers, *, final):
    """Apply the same conditional rules to drafts, submissions, workbooks and restores."""
    if not isinstance(answers, dict) or answers.keys() - {f['key'] for f in FORM['fields']}:
        raise ValueError('请核对 VTE 检查表条目')
    clean, issues = {}, []
    risk = 'pending'
    complete = True
    for field in FORM['fields']:
        key, label = field['key'], field['label']
        raw = answers.get(key, {})
        if not isinstance(raw, dict) or raw.keys() - {'status', 'note'}:
            raise ValueError(label + '填写格式有误')
        status = raw.get('status', 'pending')
        if not isinstance(status, str) or status not in field['choices']:
            raise ValueError(label + '选项无效')
        note = planning.text(raw.get('note', ''), 500, optional=True)
        if key == 'risk':
            risk = status
        if field['risks'] and risk not in field['risks']:
            if status != 'pending' or note:
                raise ValueError(label + '与已选风险阶段不符，请核对后留空或调整风险阶段')
            continue
        missing = status == 'pending'
        reason = _needs_reason(field, status)
        if missing or (reason and not note):
            complete = False
            if final:
                raise ValueError(label + ('尚未核完，请选择' if missing else '请填写说明或原因'))
        if status == 'fail':
            issues.append(label + ' · ' + note)
        if key in answers:
            clean[key] = dict(status=status, note=note)
    # The overall judgment is independent of individual findings. Never infer a grade.
    return dict(answers=clean, issues=issues, grade='', deduction=0, heavy=[], complete=complete)


def physician_no(settings, ref):
    entry = settings.get('physicians', {}).get(ref)
    return entry['employee_no'] if entry else ''


def bind_roster(plan, rows, people):
    """Keep the selected physician tied to the staff identity used at dispatch."""
    if plan['settings']['unit'] != 'case':
        raise ValueError('VTE 按病历抽查，风险阶段在同一份表内核查')
    doctors = {p['employee_no']: p for p in people if p['category'] == '医生'}
    seen, assigned = set(), {}
    for entry, raw in zip(plan['rows'], rows):
        ref = entry['ref']
        if ref in seen:
            raise ValueError('VTE 名单中同一病历只能列一行，请在检查表内选择实际经历的风险阶段')
        seen.add(ref)
        number = planning.text(raw.get('physician_no', ''), 100, optional=True)
        if not number:
            continue
        if number not in doctors:
            raise ValueError('请核对第 %d 行主治医师工号，需匹配在职医生并保留前导零' % len(seen))
        entry['physician_no'] = number
        assigned[ref] = dict(id=doctors[number]['id'], employee_no=number)
    plan['settings']['physicians'] = assigned
