"""Sampling and dispatch. The preview and publish paths use exactly the same selector."""
from collections import Counter
from datetime import date
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
import re
import secrets

FULL = {'blood', 'implant', 'surgery'}


def record_stage(value, kind=None):
    required = {'running': '运行', 'archive': '归档'}.get(kind)
    if value in ('', None):
        return required or '归档'
    if value == '终末':
        value = '归档'
    if value not in ('运行', '归档') or (required and required != value):
        raise ValueError('病历阶段须为运行或归档，且应与常规检查类型一致')
    return value


def text(value, limit=100, optional=False):
    if not isinstance(value, str):
        raise ValueError('请填写文本')
    value = value.strip()
    if (not optional and not value) or len(value) > limit or any(
            ord(c) < 32 and c not in '\n\r\t' or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise ValueError(f'请核对必填内容，文本最多 {limit} 字')
    return value


def check_date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d\d-\d\d', value):
        raise ValueError('日期格式应为 YYYY-MM-DD')
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError('日期无效') from None
    return value


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def routing(data, accounts, *, id_type=int):
    mode = data.get('method')
    ids = data.get('inspectors')
    fixed = data.get('fixed', {})
    if (mode not in ('fixed', 'rotate', 'balance', 'mixed') or not isinstance(ids, list)
            or not ids or any(type(i) is not id_type or i not in accounts for i in ids)
            or len(set(ids)) != len(ids) or not isinstance(fixed, dict)
            or any(type(v) is not id_type or v not in ids or text(k, 60) != k for k,v in fixed.items())):
        raise ValueError('请核对分派方式、参与人员及科室固定分工')
    return dict(method=mode, inspectors=ids, fixed=fixed if mode in ('fixed','mixed') else {})


def _choose(cases, unit, rate, seed, selected_count):
    groups = {}
    for idx, row in enumerate(cases):
        group = row['ref'] if unit == 'case' else idx
        groups.setdefault(group, []).append(idx)
    total = len(groups)
    target = int((rate * total / 100).to_integral_value(rounding=ROUND_CEILING))
    if selected_count not in (None, ''):
        if not str(selected_count).isascii() or not str(selected_count).isdigit() or len(str(selected_count)) > 5:
            raise ValueError('应抽数须为整数')
        target = int(selected_count)
        if not 1 <= target <= total:
            raise ValueError('请核对应抽数与清单数量')
    ordered = sorted(groups, key=lambda key: hashlib.sha256((seed+dump(key)).encode()).digest())
    chosen = set(ordered[:target])
    return groups, chosen, total, target


def plan(con, user, body, catalog):
    month = text(body.get('month'), 7)
    if body.get('mode') == 'monthly' and isinstance(body.get('kind'), str) and con.execute(
            "SELECT id FROM tasks WHERE mode='monthly' AND month=? AND kind=?", (month,body['kind'])).fetchone():
        raise ValueError('本月该项已派发，额外检查请选临时专项')
    names = {u['id']: u['name'] for u in con.execute(
        "SELECT id,name FROM users WHERE active=1 AND role='inspector' ORDER BY id")}
    return build_plan(body, catalog, names, user, seed=body.get('seed') or secrets.token_hex(16))


def build_plan(body, catalog, names, user, *, seed, id_type=int, keep_case=False):
    """Deterministic preview shared by the independent portal and the single-user desktop."""
    month = text(body.get('month'), 7)
    start = date.fromisoformat(check_date(month+'-01'))
    due = check_date(body.get('due'))
    kind, mode = body.get('kind'), body.get('mode')
    if not isinstance(kind, str) or kind not in catalog or mode not in ('monthly','special','direct'):
        raise ValueError('请核对检查类别和任务类型')
    title = text(body.get('title') or catalog[kind]['title'])
    source = text(body.get('source'), 140)
    basis = text(body.get('basis',''), 240, optional=kind not in ('path','vte'))
    cases = body.get('rows')
    if not isinstance(cases,list) or len(cases)>2000 or not cases and (
            mode != 'monthly' or body.get('zero') is not True):
        raise ValueError('请提供 1–2000 条名单，确无应查对象须单独确认')
    seen, rows = set(), []
    for r in cases:
        if not isinstance(r, dict):
            raise ValueError('名单格式有误')
        fields = (text(r.get('ref'),64), text(r.get('dept'),60), text(r.get('event',''),80,True))
        if fields in seen:
            raise ValueError('同一编号、科室和事件重复。多次治疗或多种材料请填写不同事件编号')
        if any('\n' in v or '\t' in v or '\r' in v for v in fields):
            raise ValueError('名单字段不可换行或包含制表符')
        seen.add(fields)
        stage = record_stage(r.get('stage'), kind)
        rows.append(dict(zip(('ref','dept','event'),fields),stage=stage))
    if not isinstance(seed, str) or not re.fullmatch('[a-f0-9]{32}',seed):
        raise ValueError('请重新预览')
    sample = mode=='monthly' and kind not in FULL or mode=='special' and body.get('sample') is True
    unit = body.get('unit','case') if sample else 'case'
    if unit not in ('case','event'):
        raise ValueError('抽样单位无效')
    raw = str(body.get('rate','')) if sample and rows else '100'
    if not re.fullmatch(r'[0-9]{1,3}(\.[0-9]{1,3})?',raw) or not 0 < Decimal(raw) <= 100:
        raise ValueError('抽查比例须大于 0 且不超过 100%')
    groups, chosen, population, selected = _choose(rows,unit,Decimal(raw),seed,
                                                   body.get('count') if sample and rows else None)
    settings = dict(unit=unit, rate=raw, seed=seed, source=source, basis=basis, sample=sample)
    if mode=='direct' or not rows:
        settings.update(method='direct' if rows else 'zero', inspectors=[user['id']],fixed={})
        names = {user['id']: user['name']}
    else:
        settings.update(routing(body,names,id_type=id_type))
    ids = settings['inspectors']
    method = settings['method']
    shift = (start.year*12+start.month-1)%len(ids) if method in ('rotate','mixed') else 0
    order = ids[shift:]+ids[:shift]
    load = Counter()
    planned = [g for g in groups if g in chosen]
    # Workbooks are handed off per person. Sample events independently, then
    # keep all selected events of one admission in that person's workbook.
    if keep_case and unit == 'event':
        by_case = {}
        for key in planned:
            by_case.setdefault(rows[key]['ref'], []).append(key)
        groups = by_case
        planned = list(groups)
    # Assign pinned departments first so their actual workloads count toward balancing.
    pins = settings['fixed']
    def pinned(key):
        targets = {pins[rows[i]['dept']] for i in groups[key] if rows[i]['dept'] in pins}
        if len(targets)>1:
            raise ValueError('同一住院跨科室固定给不同人员，请统一分工或改用均分')
        return next(iter(targets),None)
    planned.sort(key=lambda key:pinned(key) is None)
    for index, key in enumerate(planned):
        ident = pinned(key)
        if ident is None:
            if method in ('balance','mixed'):
                ident = min(order,key=lambda uid:load[uid])
            elif method == 'rotate':
                ident = order[index % len(order)]
            else:
                ident = order[0]
        load[ident] += len(groups[key]) if unit == 'event' else 1
        for i in groups[key]:
            rows[i].update(inspector=ident,name=names[ident])
    data = dict(month=month,mode=mode,kind=kind,title=title,due=due,settings=settings,
                rows=rows,population=population,selected=selected,
                workers=[dict(id=i,name=names[i],count=load[i]) for i in ids])
    data['fingerprint']=hashlib.sha256(dump(data).encode()).hexdigest()
    return data
