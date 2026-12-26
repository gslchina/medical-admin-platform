"""Medical office quality checks in the local workbench, with no portal accounts."""
import base64
import hashlib
import json
import re
import secrets
from collections import Counter
from datetime import datetime

from qc_portal import planning

from .db import Conflict, ValidationError
from .migrations import log_migration, run_migration, table_exists
from .schema import is_employed, is_qc_inspector
from . import quality_vte

KEY = 'quality_schema_version'
VERSION = 1
KINDS = ('running', 'archive', 'blood', 'implant', 'surgery', 'critical', 'vte')
READ = {'overview', 'list', 'template', 'roster', 'preview', 'detail', 'summary', 'export', 'preview_excel'}
WRITE = {'publish', 'draft', 'submit_case', 'review', 'return', 'rectify', 'reply', 'verify', 'redo', 'import_excel'}
TABLES = {
    'quality_tasks': """
        id INTEGER PRIMARY KEY, month TEXT NOT NULL, kind TEXT NOT NULL, mode TEXT NOT NULL,
        title TEXT NOT NULL, due TEXT NOT NULL, settings TEXT NOT NULL,
        population INTEGER NOT NULL, selected INTEGER NOT NULL, created TEXT NOT NULL""",
    'quality_cases': """
        id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES quality_tasks(id),
        ref TEXT NOT NULL, dept TEXT NOT NULL, event TEXT NOT NULL, stage TEXT NOT NULL,
        inspector TEXT NOT NULL, worker TEXT NOT NULL, state TEXT NOT NULL,
        result TEXT NOT NULL DEFAULT '{}', channel TEXT NOT NULL DEFAULT '',
        feedback TEXT NOT NULL DEFAULT '', request TEXT NOT NULL DEFAULT '',
        deadline TEXT NOT NULL DEFAULT '', response TEXT NOT NULL DEFAULT '',
        revision INTEGER NOT NULL DEFAULT 1, updated TEXT NOT NULL""",
    'quality_history': """
        item INTEGER NOT NULL REFERENCES quality_cases(id), revision INTEGER NOT NULL,
        action TEXT NOT NULL, at TEXT NOT NULL, note TEXT NOT NULL, snapshot TEXT NOT NULL""",
}
SELECT = """SELECT c.*,t.month,t.title,t.due,t.mode,t.kind,t.settings,t.population,t.selected
            FROM quality_cases c JOIN quality_tasks t ON t.id=c.task """


def catalog():
    from qc_portal import forms
    shared = forms.catalog()
    result = {key: shared[key] for key in KINDS}
    result['vte'] = quality_vte.FORM
    result['running'] = dict(forms.running_form(), legacy=shared['running'])
    return result


def running80(task, settings=None):
    """Read the frozen task version, never a version claimed by the submitted answers."""
    if task['kind'] != 'running':
        return False
    if settings is None:
        settings = json.loads(task['settings'])
    return settings.get('running80') is True


def validate_answers(task, answers, *, final):
    kind = task['kind']
    if kind == 'vte':
        return quality_vte.validate(answers, final=final)
    from qc_portal import forms
    if running80(task):
        return forms.validate_running(answers, final=final)
    return forms.validate(kind, answers, final=final)


def _columns(table):
    return [field.split()[0] for field in TABLES[table].split(',')]


def quality_version(conn):
    marker = conn.execute('SELECT value FROM meta WHERE key=?', (KEY,)).fetchone()
    if marker and marker[0] != str(VERSION):
        raise ValidationError('病历质控数据版本不支持')
    for table in TABLES:
        if not table_exists(conn, table):
            if marker:
                raise ValidationError('病历质控台账不完整')
            continue
        if [r[1] for r in conn.execute(f'PRAGMA table_info({table})')] != _columns(table):
            raise ValidationError('病历质控数据结构不匹配')
        if not marker and conn.execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone():
            raise ValidationError('病历质控台账缺少版本标记')
    return VERSION if marker else None


def create_quality(conn):
    for table, fields in TABLES.items():
        constraint = ', PRIMARY KEY(item,revision)' if table == 'quality_history' else ''
        conn.execute(f'CREATE TABLE IF NOT EXISTS {table}({fields}{constraint})')
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS quality_monthly
                    ON quality_tasks(month, kind) WHERE mode='monthly'""")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS quality_identity
                    ON quality_cases(task, ref, dept, event)""")
    conn.execute('CREATE INDEX IF NOT EXISTS quality_state ON quality_cases(state)')
    conn.execute('INSERT INTO meta VALUES(?,?)', (KEY, str(VERSION)))


def restore_quality(source, destination):
    """Copy only known data columns. The caller owns the complete restore transaction."""
    version = quality_version(source)
    destination.execute('DELETE FROM meta WHERE key=?', (KEY,))
    for table in reversed(TABLES):
        if table_exists(destination, table):
            destination.execute(f'DELETE FROM {table}')
    if not version:
        return
    create_quality(destination)
    for table in TABLES:
        columns = _columns(table)
        names = ','.join(columns)
        destination.executemany(f'INSERT INTO {table}({names}) VALUES({",".join("?" for _ in columns)})',
                                source.execute(f'SELECT {names} FROM {table} ORDER BY rowid'))


def audit(con, num, action, note=''):
    case = dict(con.execute('SELECT * FROM quality_cases WHERE id=?', (num,)).fetchone())
    con.execute('INSERT INTO quality_history(item,revision,action,at,note,snapshot) VALUES(?,?,?,?,?,?)',
                (num, case['revision'], action, case['updated'], note, planning.dump(case)))


def summary(row, detail=False, *, settings=None):
    item = {key: row[key] for key in ('id', 'task', 'month', 'title', 'due', 'ref', 'dept', 'event',
            'stage', 'inspector', 'worker', 'state', 'revision', 'updated', 'kind', 'mode', 'channel', 'deadline')}
    result = json.loads(row['result'])
    answers = result.get('answers', {})
    checked = sum(a['status'] in ('pass', 'na', 'due') or
                  (a['status'] in ('fail', 'late', 'missing') and bool(a['note']) and
                   (key != '80' or 'count' in a))
                  for key, a in answers.items())
    item.update(nIssues=len(result.get('issues', [])), grade=result.get('grade', ''),
                complete=result.get('complete', False), checked=checked)
    if row['kind'] == 'running':
        from qc_portal import forms
        item['running80'] = running80(row, settings)
        form = forms.running_form() if item['running80'] else forms.catalog()['running']
        item['required'] = len(form['fields'])
    if row['kind'] == 'vte':
        item['defect'] = answers.get('conclusion', {}).get('status', '')
        item['checked'], item['required'] = quality_vte.progress(answers)
    if detail:
        if settings is None:
            settings = json.loads(row['settings'])
        if row['kind'] == 'vte':
            item['physician_no'] = quality_vte.physician_no(settings, row['ref'])
        item.update(result=result, basis=settings['basis'], source=settings['source'],
                    feedback=row['feedback'], request=row['request'], response=row['response'])
    return item


QUEUES = ('pending', 'check', 'review', 'rectify', 'verify', 'closed')
OPEN = "('assigned','accepted','draft','returned','submitted','rectify','replied')"


def _queue(row):
    state = row['state']
    if state == 'returned':
        return 'check' if row['mode'] == 'direct' else 'pending'
    return {'assigned': 'pending', 'accepted': 'check', 'draft': 'check',
            'submitted': 'review', 'rectify': 'rectify', 'replied': 'verify',
            'closed': 'closed', 'verified': 'closed', 'excluded': None}[state]


def _queues(rows):
    queues = {k: [] for k in QUEUES}
    for row in rows:
        key = _queue(row)
        if key:
            queues[key].append(row['id'])
    return queues


def _overview(conn, enabled):
    counts = dict.fromkeys(QUEUES[:-1], 0)
    if enabled:
        # No case identifiers, free text or staff details are needed by the dashboard.
        for row in conn.execute(f"""SELECT c.state,t.mode,COUNT(*) AS total FROM quality_cases c
                JOIN quality_tasks t ON t.id=c.task WHERE c.state IN {OPEN} GROUP BY c.state,t.mode"""):
            counts[_queue(row)] += row['total']
    return counts


def _month(body):
    month = planning.text(body.get('month'), 7)
    planning.check_date(month + '-01')
    return month


def _directory(store, conn, today):
    snapshot = store.snapshot(conn, today, entities=('people', 'departments'))
    directors = {d.get('director') for d in snapshot['departments'].values() if d['status'] == '启用'}
    people = [dict(id=p['id'], name=p['name'], employee_no=p['employee_no'], department=p.get('department', ''),
                   category=p['category'], inspector=is_qc_inspector(p) and p['id'] not in directors)
              for p in snapshot['people'].values() if is_employed(p)]
    departments = [dict(id=d['id'], name=d['name']) for d in snapshot['departments'].values()
                   if d['status'] == '启用']
    return people, departments


def _list(store, conn, body, enabled):
    month = _month(body)
    today = store.timestamp()[:10]
    people, departments = _directory(store, conn, today)
    rows, other, tasks = [], [], []
    if enabled:
        rows = [summary(r) for r in conn.execute(
            SELECT + ' WHERE t.month=? ORDER BY t.id DESC,c.id', (month,))]
        other = [summary(r) for r in conn.execute(
            SELECT + f' WHERE t.month<>? AND c.state IN {OPEN} ORDER BY t.due,c.id', (month,))]
        for row in conn.execute('SELECT * FROM quality_tasks WHERE month=? ORDER BY id DESC', (month,)):
            tasks.append(dict(row) | {'settings': json.loads(row['settings'])})
    return dict(revision=store.revision(conn), month=month, today=today, rows=rows, other=other, tasks=tasks,
                queues=_queues(rows), otherQueues=_queues(other), people=people, departments=departments,
                catalog=catalog())


def _plan(store, conn, body, today, enabled):
    people, departments = _directory(store, conn, today)
    names = {p['id']: p['name'] + ' · ' + p['employee_no'] for p in people
             if p['inspector'] or body.get('allStaff') is True}
    vte = body.get('kind') == 'vte'
    running = body.get('kind') == 'running'
    forms = catalog()
    if (vte or running) and not body.get('basis'):
        body = dict(body, basis=forms[body['kind']]['basis'])
    plan = planning.build_plan(body, forms, names, {'id': '', 'name': '医务科'},
                               seed=body.get('seed') or secrets.token_hex(16), id_type=str, keep_case=True)
    allowed = {'dept', 'ref', 'event', 'stage'}
    if vte:
        allowed.add('physician_no')
    if any(set(row) - allowed for row in body['rows']):
        raise ValidationError('名单只接受病历代号、科室、事件编号和病历阶段' + ('及主治医师工号' if vte else ''))
    if vte:
        quality_vte.bind_roster(plan, body['rows'], people)
    if running:
        plan['settings']['running80'] = True
    if vte or running:
        # Bind both physician links and the form version to the confirmed preview.
        plan.pop('fingerprint')
        plan['fingerprint'] = hashlib.sha256(planning.dump(plan).encode('utf-8')).hexdigest()
    valid = {d['name'] for d in departments}
    if any(row['dept'] not in valid for row in plan['rows']) or set(plan['settings']['fixed']) - valid:
        raise ValidationError('请核对名单及固定分工中的科室名称，须与当前启用的科室一致')
    if plan['mode'] != 'direct':
        from qc_portal.exchange import MAX_TASKS
        counts = Counter(r['ref'] for r in plan['rows'] if 'inspector' in r)
        if any(n > MAX_TASKS for n in counts.values()):
            raise ValidationError(f'同一份病历入选事件超过 {MAX_TASKS} 条，无法在一张派发表内交接，请核对名单')
    if enabled and plan['mode'] == 'monthly' and conn.execute(
            "SELECT 1 FROM quality_tasks WHERE month=? AND kind=? AND mode='monthly'",
            (plan['month'], plan['kind'])).fetchone():
        raise ValidationError('本月该项已派发，额外检查请选临时专项')
    return plan


def _publish(conn, plan, stamp):
    records = conn.execute('SELECT settings FROM quality_tasks WHERE month=? AND kind=? AND mode=?',
                           (plan['month'], plan['kind'], plan['mode']))
    if any(json.loads(r[0])['seed'] == plan['settings']['seed'] for r in records):
        raise Conflict('本次任务已派发，请刷新核对')
    task = conn.execute("""INSERT INTO quality_tasks(month,kind,mode,title,due,settings,population,selected,created)
        VALUES(:month,:kind,:mode,:title,:due,:settings,:population,:selected,:created)""",
        dict(plan, settings=planning.dump(plan['settings']), created=stamp)).lastrowid
    direct = plan['mode'] == 'direct'
    for row in plan['rows']:
        included = 'inspector' in row
        state = ('accepted' if direct else 'assigned') if included else 'excluded'
        item = conn.execute("""INSERT INTO quality_cases(task,ref,dept,event,stage,inspector,worker,state,channel,updated)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (task, row['ref'], row['dept'], row['event'], row['stage'], row.get('inspector', ''),
                 row.get('name', ''), state, 'direct' if direct else '', stamp)).lastrowid
        audit(conn, item, 'direct' if direct else 'publish' if included else 'excluded')
    return dict(task=task, selected=plan['selected'])


def _record(store, conn, action, result, stamp):
    conn.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                 (stamp, '病历质控', planning.dump({'action': action})))
    result['storeRevision'] = store.revision(conn)
    return result


def _workbook(body):
    from qc_portal import exchange
    if body['action'] == 'template':
        return {'file': base64.b64encode(exchange.template(vte=body.get('kind') == 'vte')).decode('ascii')}
    content = body.get('file')
    if not isinstance(content, str) or len(content) > 4 * ((exchange.MAX_BYTES + 2) // 3):
        raise ValidationError('请上传 5 MiB 以内的名单模板')
    return {'rows': exchange.roster(base64.b64decode(content, validate=True), vte=body.get('kind') == 'vte')}


def _require(condition):
    if not condition:
        raise ValidationError('病历质控记录不完整')


def _validate_history(conn, case, task, first):
    allowed = {'direct': 'accepted', 'publish': 'assigned', 'excluded': 'excluded',
               'draft': 'draft', 'submit': 'submitted', 'excel': 'submitted',
               'review': 'closed', 'return': 'returned', 'rectify': 'rectify',
               'reply': 'replied', 'redo': 'rectify', 'verify': 'verified'}
    transitions = {'assigned': ('excel',), 'accepted': ('draft', 'submit'), 'draft': ('draft', 'submit'),
                   'returned': ('draft', 'submit') if first == 'direct' else ('excel',),
                   'submitted': ('review', 'return', 'rectify'), 'rectify': ('reply',),
                   'replied': ('redo', 'verify')}
    last = None
    for i, event in enumerate(conn.execute(
            'SELECT * FROM quality_history WHERE item=? ORDER BY revision', (case['id'],)), 1):
        action = event['action']
        previous, last = last, json.loads(event['snapshot'])
        _require(action in (transitions.get(previous['state'], ()) if previous else (first,)))
        _require(datetime.fromisoformat(event['at']).utcoffset() is not None)
        _require(event['revision'] == last['revision'] == i and event['at'] == last['updated']
                 and allowed[action] == last['state'])
        _require(all(last[k] == case[k] for k in ('id', 'task', 'ref', 'dept', 'event', 'stage', 'worker', 'inspector')))
        if action in ('draft', 'submit', 'excel'):
            result = json.loads(last['result'])
            _require(result == validate_answers(task, result['answers'], final=action != 'draft'))
        else:
            _require(last['result'] == (previous['result'] if previous else '{}'))
        if last['response']:
            response = json.loads(last['response'])
            for key in ('cause', 'measures', 'proof'):
                planning.text(response[key], 1200)
        if last['state'] in ('rectify', 'replied', 'verified'):
            planning.check_date(last['deadline'])
            planning.text(last['request'], 1200)
            _require(last['state'] == 'rectify' or last['response'])
    _require(last == dict(case))


def _validate_records(conn):
    """Check frozen assignments and audit continuity without applying today's roster to history."""
    names, departments, doctors = set(), set(), set()
    for entity, key, payload in conn.execute(
            "SELECT entity,id,payload FROM versions WHERE entity IN ('people','departments')"):
        data = json.loads(payload)
        if entity == 'people':
            names.add((key, data['name'] + ' · ' + data['employee_no']))
            if data.get('category') == '医生' and is_employed(data):
                doctors.add((key, data['employee_no']))
        else:
            departments.add(data['name'])
    tasks = {}
    for task in conn.execute('SELECT * FROM quality_tasks'):
        settings = json.loads(task['settings'])
        _require(task['kind'] in KINDS and task['mode'] in ('monthly', 'special', 'direct'))
        _require('running80' not in settings or running80(task, settings))
        _require(datetime.fromisoformat(task['created']).utcoffset() is not None)
        _month(dict(task))
        planning.check_date(task['due'])
        planning.text(task['title'])
        planning.text(settings['source'], 140)
        planning.text(settings['basis'], 240, True)
        _require(re.fullmatch('[a-f0-9]{32}', settings['seed']))
        _require(settings['unit'] in ('case', 'event') and isinstance(settings['inspectors'], list))
        _require(0 <= task['selected'] <= task['population'] <= 2000)
        _require(task['selected'] or (task['population'] == 0 and task['mode'] == 'monthly'))
        if task['mode'] == 'direct' or (task['mode'] == 'monthly' and task['kind'] in planning.FULL):
            _require(task['population'] == task['selected'])
        if task['kind'] == 'vte':
            _require(settings['unit'] == 'case' and isinstance(settings['physicians'], dict))
            planning.text(settings['basis'], 240)
            for link in settings['physicians'].values():
                _require(set(link) == {'id', 'employee_no'} and (link['id'], link['employee_no']) in doctors)
        tasks[task['id']] = (task, settings)
    _require(tasks)
    if conn.execute("""SELECT 1 FROM quality_history h LEFT JOIN quality_cases c ON c.id=h.item
                       WHERE c.id IS NULL LIMIT 1""").fetchone():
        raise ValidationError('质控历史缺少检查明细')
    progress = {}
    for case in conn.execute('SELECT * FROM quality_cases ORDER BY task,id'):
        task, settings = tasks[case['task']]
        _require(case['dept'] in departments and planning.record_stage(case['stage'], task['kind']) == case['stage'])
        included = case['state'] != 'excluded'
        unit = case['ref'] if settings['unit'] == 'case' else case['id']
        units = progress.setdefault(case['task'], {})
        if task['kind'] == 'vte':
            _require(unit not in units)
        _require(units.setdefault(unit, included) == included)
        if task['mode'] == 'direct':
            first = 'direct'
            _require(included and not case['inspector'] and case['worker'] == '医务科')
        elif included:
            first = 'publish'
            _require(case['inspector'] in settings['inspectors'] and (case['inspector'], case['worker']) in names)
        else:
            first = 'excluded'
            _require(not case['inspector'] and not case['worker'])
        _validate_history(conn, case, task, first)
    for num, (task, settings) in tasks.items():
        units = progress.get(num, {})
        if task['kind'] == 'vte':
            _require(settings['physicians'].keys() <= units.keys())
        _require(len(units) == task['population'] and sum(units.values()) == task['selected'])


class Quality:
    def __init__(self, store):
        self.store = store

    def validate_stored(self, conn):
        if not quality_version(conn):
            return
        try:
            _validate_records(conn)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            raise ValidationError('病历质控任务、人员关联、检查结果或办理历史不完整') from error

    def change(self, body, *, folder=None):
        action = body.get('action') if isinstance(body, dict) else None
        if not isinstance(action, str) or action not in READ | WRITE:
            raise ValidationError('病历质控请求无效')
        try:
            return self._change(action, body, folder)
        except ValidationError:
            raise
        except ValueError as error:
            raise ValidationError(str(error)) from error

    def _change(self, action, body, folder):
        if action in ('template', 'roster'):
            return _workbook(body)

        def prepare(conn, when):
            revision = body.get('workRevision')
            if type(revision) is not int or self.store.revision(conn) != revision:
                raise Conflict('工作台资料已变化，请重新预览分派')
            plan = _plan(self.store, conn, body, when.date().isoformat(), quality_version(conn))
            if plan['fingerprint'] != body.get('fingerprint') or plan['settings']['seed'] != body.get('seed'):
                raise Conflict('名单、抽样或分工已变化，请重新预览')
            return plan

        def write(conn, plan, when, backup=None):
            if backup is not None:
                self.store.check_backup(backup)
                create_quality(conn)
                log_migration(conn, 'quality', VERSION, when, {'tasks': 0})
            stamp = when.isoformat(timespec='seconds')
            result = _record(self.store, conn, action, _publish(conn, plan, stamp), stamp)
            result['revision'] = result['storeRevision']
            if backup is not None:
                result['before_migration'] = backup.name
            return result

        with self.store.connect() as conn:
            conn.execute('BEGIN' if action in READ else 'BEGIN IMMEDIATE')
            enabled = quality_version(conn)
            if action == 'overview':
                return _overview(conn, enabled)
            if action == 'list':
                return _list(self.store, conn, body, enabled)
            if action == 'preview':
                plan = _plan(self.store, conn, body, self.store.timestamp()[:10], enabled)
                return dict(plan, workRevision=self.store.revision(conn))
            if action == 'publish':
                if enabled:
                    when = self.store.local_now()
                    return write(conn, prepare(conn, when), when)
            elif enabled:
                from . import quality_cases
                stamp = self.store.timestamp()
                result = quality_cases.handle(conn, action, body, when=stamp)
                return _record(self.store, conn, action, result, stamp) if action in WRITE else result
            elif action == 'summary':
                from qc_portal import exchange
                raw = exchange.summary([], catalog(), _month(body))
                return {'file': base64.b64encode(raw).decode('ascii')}
            else:
                raise ValidationError('请先派发任务或发起医务科抽检')
        return run_migration(self.store, 'quality', prepare, write, folder=folder)
