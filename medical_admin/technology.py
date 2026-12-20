"""Medical technology ledger. Each save appends an administrative fact or a revision."""
from collections import defaultdict
from datetime import datetime
import json
import re
import unicodedata
from uuid import uuid4

from .db import Conflict, ValidationError, iso
from .metrics import selection
from .migrations import log_migration, run_migration, table_exists
from .office import Office, Training

KEY = 'technology_schema_version'
VERSION = 1
TABLE = 'technology_records'
CREATE = '''CREATE TABLE IF NOT EXISTS technology_records(
    seq INTEGER PRIMARY KEY, id TEXT NOT NULL, action TEXT NOT NULL,
    payload TEXT NOT NULL, created TEXT NOT NULL)'''


def technology_version(conn):
    row = conn.execute('SELECT value FROM meta WHERE key=?', (KEY,)).fetchone()
    if row and row[0] != str(VERSION):
        raise ValidationError('医疗技术管理数据版本不支持')
    exists = table_exists(conn, TABLE)
    if row and not exists:
        raise ValidationError('医疗技术台账不完整')
    if not row and exists and conn.execute('SELECT 1 FROM technology_records LIMIT 1').fetchone():
        raise ValidationError('医疗技术台账缺少版本标记')
    return VERSION if row else None


def restore_technology(source, destination):
    version = technology_version(source)
    destination.execute('DELETE FROM meta WHERE key=?', (KEY,))
    if table_exists(destination, TABLE):
        destination.execute('DELETE FROM technology_records')
    if version:
        destination.execute(CREATE)
        destination.execute('INSERT INTO meta VALUES(?,?)', (KEY, str(version)))
        rows = source.execute('SELECT seq,id,action,payload,created FROM technology_records ORDER BY seq')
        destination.executemany('INSERT INTO technology_records VALUES(?,?,?,?,?)', rows)


# The schema is a closed list. There is no patient, case, file or free-form clinical field.
DEFAULTS = {
    'catalog': dict(code='', name='', category='医疗技术', status='在用'),
    'project': dict(technology='', department='', owner='', applied='', reference='',
                    technical='待审', technical_on='', ethics='待审', ethics_on='',
                    admission='待定', admitted='', first='', filing='待备案', filed='',
                    status='筹备', due='', training='', office=''),
    'evaluation': dict(project='', date='', result='继续开展', due='', reference=''),
    'achievement': dict(project='', date='', name='', result='已申报', reference=''),
    'authorization': dict(project='', person='', decision='授权', effective='', until='',
                          scope='', grade='', reference='', training=''),
}
REVIEWS = ('待审', '通过', '补正', '未通过', '不适用')
OPTIONS = {
    'catalog': dict(category=('医疗技术','分级手术'), status=('在用','暂停','停用')),
    'project': dict(technical=REVIEWS, ethics=REVIEWS, admission=('待定','准入','未准入'),
                    filing=('待备案','已备案','不适用'), status=('筹备','开展中','暂停','终止')),
    'evaluation': dict(result=('继续开展','待复核','整改','暂停','终止')),
    'achievement': dict(result=('已申报','待补正','获批','未获批','撤回')),
    'authorization': dict(decision=('授权','复核','变更','终止'), grade=('','一级','二级','三级','四级')),
}
DATES = {'applied','technical_on','ethics_on','admitted','first','filed','date','due','effective','until'}
REQUIRED = {
    'catalog': ('code','name'), 'project': ('technology','department','owner','applied'),
    'evaluation': ('project','date'), 'achievement': ('project','date','name'),
    'authorization': ('project','person','effective','scope'),
}
IDENTITY = {'catalog': ('code','category'), 'project': ('technology','department'),
            'evaluation': ('project',), 'achievement': ('project',)}
LABELS = dict(code='目录编号',name='名称',technology='目录技术',department='申报科室',owner='负责人',
              project='分科项目',person='人员',applied='申报日期',date='登记日期',scope='授权范围',
              effective='生效日期',technical='技术审查',ethics='伦理审查',admission='准入',
              filing='备案',reference='文号',due='下次评价日期',until='有效期至',category='类别',
              training='培训任务',office='办公事项',grade='手术分级',status='状态',result='结果',
              decision='决定',technical_on='技术审查日期',ethics_on='伦理审查日期',admitted='准入决定日期',
              first='首次开展日期',filed='备案日期')


def normalized(text):
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def fields(action, entry):
    if not isinstance(entry, dict) or set(entry) - DEFAULTS[action].keys():
        raise ValidationError('请仅登记规定的医疗技术管理字段')
    record = DEFAULTS[action] | entry
    for key, value in record.items():
        label = LABELS[key]
        if (not isinstance(value, str) or len(value)>160 or any(ord(ch)<32 for ch in value)):
            raise ValidationError(label+'内容无效或过长')
        record[key] = value = value.strip()
        if not value and key in REQUIRED[action]:
            raise ValidationError('请填写或选择'+label)
        if key in DATES and value and iso(value)!=value:
            raise ValidationError('请核对'+label)
        if key in OPTIONS[action] and value not in OPTIONS[action][key]:
            raise ValidationError('请选择有效的'+label)
    return record


def validate_project(row):
    for result, stamp, needs_date in (
        ('technical','technical_on',row['technical']!='待审'),
        ('ethics','ethics_on',row['ethics']!='待审'),
        ('admission','admitted',row['admission']!='待定'),
        ('filing','filed',row['filing']=='已备案'),
    ):
        if bool(row[stamp])!=needs_date:
            raise ValidationError('请一起核对'+LABELS[result]+'结果和日期')
    for key in ('technical_on','ethics_on','admitted','first','filed','due'):
        if row[key] and row[key]<row['applied']:
            raise ValidationError(LABELS[key]+'不能早于申报日期')
    if row['first'] and row['admitted'] and row['admission']=='准入' and row['first']<row['admitted']:
        raise ValidationError('首次开展日期早于登记的准入日期，请核对')


def validate_permission(row, project, catalog, previous):
    if row['effective']<project['applied']:
        raise ValidationError('授权生效日期不能早于项目申报')
    if bool(row['grade'])!=(catalog['category']=='分级手术'):
        raise ValidationError('分级手术需逐项选择级别，其他技术不填写手术级别')
    if row['until'] and (row['until']<row['effective'] or row['decision']=='终止'):
        raise ValidationError('请核对授权有效期，终止无需填写有效期')
    if previous and previous['effective']>=row['effective']:
        raise ValidationError('同人同项目请按生效日顺序登记，每日一条')
    open_record = previous and previous['decision']!='终止'
    if not open_record and row['decision']!='授权':
        raise ValidationError('请先登记该人员在这一项目的授权')
    if open_record and row['decision']=='授权' and (
            not previous['until'] or previous['until']>=row['effective']):
        raise ValidationError('已有在期授权，请登记变更或复核')
    if row['decision'] in ('终止','复核') and any(row[k]!=previous[k] for k in ('scope','grade')):
        raise ValidationError('复核或终止请沿用原授权范围和手术级别，范围调整请登记变更')


def review_issues(row, evaluation, today):
    """These are reminders only. Decisions are always entered explicitly."""
    issues = []
    if row['status']=='终止':
        return issues
    for key in ('technical','ethics'):
        if row[key] not in ('通过','不适用'):
            issues.append(LABELS[key]+' · '+row[key])
    if row['admission']!='准入':
        issues.append('准入'+row['admission'] if row['admission']=='待定' else '未准入')
    elif not row['first']:
        issues.append('待登记首例')
    if row['filing']=='待备案':
        issues.append('待备案')
    if not (row['reference'] or row['office']):
        issues.append('缺申报依据')
    if evaluation and evaluation['result'] in ('整改','待复核'):
        issues.append('评价'+evaluation['result'])
    due = evaluation['due'] if evaluation else row['due']
    if due and due<=today:
        issues.append('评价逾期' if due<today else '今日评价')
    elif not due and row['status']=='开展中':
        issues.append('待填评价日')
    if row['status']=='开展中' and row['admission']!='准入':
        issues.append('开展状态待核')
    return issues


class Ledger:
    """Replay the same rules on write and on restore. Catalog and project ids are stable."""

    def __init__(self, conn):
        self.rows = {k:{} for k in DEFAULTS}
        self.history = defaultdict(list)
        self.latest_grant = {}
        self.uniques = defaultdict(dict)
        self.earliest = {}
        self.references = {
            k:{r[0] for r in conn.execute('SELECT DISTINCT id FROM versions WHERE entity=?',(k,))}
            for k in ('people','departments')
        }

    def put(self, action, key, raw, stamp, *, restoring=False):
        if action not in DEFAULTS or not isinstance(key, str) or not re.fullmatch(r'MT-[a-f0-9]{32}',key):
            raise ValidationError('医疗技术记录标识无效')
        if not isinstance(stamp,str) or datetime.fromisoformat(stamp).utcoffset() is None:
            raise ValidationError('医疗技术登记时间缺少时区')
        old = self.rows[action].get(key)
        if any(key in rows for kind, rows in self.rows.items() if kind!=action):
            raise ValidationError('医疗技术记录类型不一致')
        if old and action=='authorization':
            raise ValidationError('逐项授权只能追加变更，不能覆盖历史')
        row = fields(action, raw)
        if restoring and raw!=row:
            raise ValidationError('医疗技术记录缺少字段或格式无效')
        if old and any(old[k]!=row[k] for k in IDENTITY[action]):
            raise ValidationError('请保留原编号、类别及项目归属')
        for field, resource in [('owner','people'),('department','departments'),('person','people')]:
            if field in row and row[field] not in self.references[resource]:
                raise ValidationError('请选择现有的'+LABELS[field])
        if action=='catalog':
            for field in ('name','code'):
                value = normalized(row[field])
                if self.uniques[field].get(value,key)!=key:
                    raise ValidationError(LABELS[field]+'已登记，请复用全院目录')
                if old:
                    self.uniques[field].pop(normalized(old[field]))
                self.uniques[field][value] = key
        elif action=='project':
            if row['technology'] not in self.rows['catalog']:
                raise ValidationError('请选择全院目录中的技术')
            cross_key = (row['technology'],row['department'])
            if self.uniques['projects'].get(cross_key,key)!=key:
                raise ValidationError('本科室已有同一项目，请在原记录上更新')
            self.uniques['projects'][cross_key] = key
            validate_project(row)
            if key in self.earliest and row['applied']>self.earliest[key]:
                raise ValidationError('申报日期不能晚于已有评价、申报或授权记录')
        else:
            project = self.rows['project'].get(row['project'])
            if not project:
                raise ValidationError('请选择有效的分科项目')
            on = row.get('date') or row.get('effective')
            if on<project['applied']:
                raise ValidationError('关联日期不能早于项目申报')
            self.earliest[project['id']] = min(on,self.earliest.get(project['id'],on))
            if action=='authorization':
                grant = (row['project'],row['person'])
                validate_permission(row,project,self.rows['catalog'][project['technology']],self.latest_grant.get(grant))
                self.latest_grant[grant] = row
            if action=='evaluation' and row['due'] and row['due']<=row['date']:
                raise ValidationError('下次评价日期必须晚于本次评价')
        self.history[key].append(dict(entry=row, created=stamp))
        self.rows[action][key] = dict(row,id=key,updated=stamp)
        return row

    def load(self, conn):
        if technology_version(conn):
            for key,action,payload,created in conn.execute(
                    'SELECT id,action,payload,created FROM technology_records ORDER BY seq'):
                self.put(action,key,json.loads(payload),created,restoring=True)
            if not self.rows['catalog']:
                raise ValidationError('技术目录数据缺失')
        return self

    def view(self, today, on, year):
        catalog = list(self.rows['catalog'].values())
        evaluations = sorted(self.rows['evaluation'].values(),key=lambda r:r['date'])
        achievements = list(self.rows['achievement'].values())
        grants = list(self.rows['authorization'].values())
        latest = {r['project']:r for r in evaluations if r['date']<=today}
        projects = []
        for r in self.rows['project'].values():
            evaluation = latest.get(r['id'])
            issues = review_issues(r,evaluation,today)
            projects.append(dict(r, issues=issues, next_due=evaluation['due'] if evaluation else r['due']))
        by_person = {}
        for r in grants:
            if r['effective']<=on:
                by_person[r['project'],r['person']] = r
        active = [r for r in by_person.values() if r['decision']!='终止' and (not r['until'] or on<=r['until'])]
        def yearly(rows, key):
            return selection(r['id'] for r in rows if r[key].startswith(year+'-'))
        # Annual totals count the dated events in the year. Never infer an approval from a first case.
        annual = dict(projects=yearly(projects,'applied'),first=yearly(projects,'first'),
                      filed=yearly(projects,'filed'), evaluations=yearly(evaluations,'date'),
                      achievements=yearly(achievements,'date'), authorizations=yearly(grants,'effective'))
        annual['admitted'] = yearly((p for p in projects if p['admission']=='准入'),'admitted')
        annual['catalog'] = selection(p['technology'] for p in projects if p['applied'].startswith(year+'-'))
        kpis = dict(catalog=selection(r['id'] for r in catalog),
                    project=selection(p['id'] for p in projects),
                    pending=selection(p['id'] for p in projects if p['issues']),
                    overdue=selection(p['id'] for p in projects if '评价逾期' in p['issues']),
                    active=selection(r['id'] for r in active))
        return dict(catalog=catalog, project=projects, evaluation=evaluations, achievement=achievements,
                    authorization=grants, history=self.history, kpis=kpis, annual=annual,
                    today=today, on=on, year=year, choices=OPTIONS)


class Technology:
    def __init__(self, store):
        self.store = store

    def validate_stored(self, conn):
        if technology_version(conn):
            Ledger(conn).load(conn)

    def read(self, on='', year=''):
        today = self.store.timestamp()[:10]
        on = on or today
        year = year or today[:4]
        if iso(on)!=on or not isinstance(year,str) or not re.fullmatch(r'[0-9]{4}',year) or year=='0000':
            raise ValidationError('请填写有效的回看日期与汇总年度')
        with self.store.connect() as conn:
            conn.execute('BEGIN')
            ledger = Ledger(conn).load(conn)
            result = ledger.view(today,on,year)
            snapshot = self.store.snapshot(conn,today,entities=('people','departments'))
            people = [dict(id=p['id'],name=p['name'],number=p.get('employee_no',''),department=p.get('department',''),
                           status=p['status']) for p in snapshot['people'].values()]
            deps = [dict(id=d['id'],name=d['name'],status=d['status']) for d in snapshot['departments'].values()]
            office = [dict(id=r['id'],title=r['title']) for r in Office(self.store).rows(conn) if r['kind']!='memos']
            training = [dict(id=r['id'],title=r['title']) for r in Training._tasks(conn).values() if r['kind']=='task']
            return dict(result, people=people, departments=deps, office=office, training=training,
                        revision=self.store.revision(conn), enabled=bool(technology_version(conn)))

    def change(self, body, *, folder=None):
        if (not isinstance(body,dict) or set(body)-{'action','entry','revision','id'}
                or type(body.get('revision')) is not int or body['revision']<0
                or not isinstance(body.get('action'),str) or body['action'] not in DEFAULTS
                or not isinstance(body.get('id',''),str)):
            raise ValidationError('医疗技术请求无效')
        action = body['action']
        key = body.get('id') or 'MT-'+uuid4().hex

        def prepare(conn, when):
            if self.store.revision(conn)!=body['revision']:
                raise Conflict('资料已变化，请刷新医疗技术台账后重试')
            ledger = Ledger(conn).load(conn)
            old = ledger.rows[action].get(key)
            if body.get('id') and old is None:
                raise ValidationError('医疗技术记录不存在，请刷新')
            row = ledger.put(action,key,body.get('entry'),when.isoformat(timespec='seconds'))
            if row.get('training') and row['training']!=(old or {}).get('training'):
                if Training._tasks(conn).get(row['training'],{}).get('kind')!='task':
                    raise ValidationError('请选择有效的培训记录')
            if row.get('office') and row['office']!=(old or {}).get('office'):
                if not any(r['id']==row['office'] and r['kind']!='memos' for r in Office(self.store).rows(conn)):
                    raise ValidationError('请选择有效的办公资料')
            return row

        def write(conn, row, when, backup=None):
            if backup is not None:
                self.store.check_backup(backup)
                conn.execute(CREATE)
                conn.execute('INSERT INTO meta VALUES(?,?)',(KEY,str(VERSION)))
                log_migration(conn,'technology',VERSION,when,{'records':0})
            stamp = when.isoformat(timespec='seconds')
            conn.execute('INSERT INTO technology_records(id,action,payload,created) VALUES(?,?,?,?)',
                         (key,action,json.dumps(row,ensure_ascii=False),stamp))
            conn.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                         (stamp,'医疗技术管理',json.dumps(dict(action=action,id=key))))
            result = dict(id=key,revision=self.store.revision(conn))
            if backup:
                result['before_migration'] = backup.name
            return result

        with self.store.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            if technology_version(conn):
                when = self.store.local_now()
                return write(conn,prepare(conn,when),when)
            if action!='catalog' or body.get('id'):
                raise ValidationError('请先建立全院技术目录')
        return run_migration(self.store,'technology',prepare,write,folder=folder)
