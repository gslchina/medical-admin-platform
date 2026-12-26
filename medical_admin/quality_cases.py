"""Medical office actions on quality cases. The caller owns the store transaction."""
import base64
import binascii
from datetime import datetime
import hashlib
import json

from qc_portal import exchange
from qc_portal.planning import check_date, dump, text

from .db import Conflict, ValidationError
from .quality import SELECT, audit, catalog, running80, summary, validate_answers
from .quality_vte import physician_no


DIRECT_EDITABLE = ('accepted', 'draft', 'returned')
EXCEL_EDITABLE = ('assigned', 'returned')
PENDING_SUBMISSION = ('assigned', 'accepted', 'draft', 'returned')


def _number(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValidationError('请核对明细号和版本')
    return value


def _get(con, number):
    row = con.execute(SELECT + ' WHERE c.id=?', (_number(number),)).fetchone()
    if row is None:
        raise Conflict('未找到检查明细，请刷新台账')
    return row


def _version(row, revision):
    if _number(revision) != row['revision']:
        raise Conflict(f"明细 #{row['id']} 已更新，请刷新后核对")


def _state(row, allowed):
    if row['state'] not in allowed:
        raise Conflict(f"明细 #{row['id']} 的当前进度不允许此操作，请刷新台账")


def _write(con, row, when, action, state, note='', **fields):
    # Only the fixed keyword arguments at the call sites supply column names.
    fields.update(state=state, updated=when)
    assignments = ','.join(f'{key}=?' for key in fields)
    changed = con.execute(
        f'UPDATE quality_cases SET {assignments},revision=revision+1 WHERE id=? AND revision=?',
        (*fields.values(), row['id'], row['revision']))
    if changed.rowcount != 1:
        raise Conflict('检查明细已更新，请刷新台账')
    audit(con, row['id'], action, note)
    return dict(id=row['id'], revision=row['revision'] + 1)


def _pending(con, row):
    """Only the open events in this assignment. Closed events stay untouched on return."""
    markers = ','.join('?' for _ in PENDING_SUBMISSION)
    return con.execute(SELECT + f' WHERE c.task=? AND c.ref=? AND c.state IN ({markers}) ORDER BY c.id',
                       (row['task'], row['ref'], *PENDING_SUBMISSION))


def _supported(row):
    if row['kind'] not in catalog():
        raise ValidationError('本项目尚缺院内明细检查表，暂不能送审')


def _direct(row):
    if row['mode'] != 'direct' or row['inspector']:
        raise ValidationError('仅医务科直接抽检可在线填写，外派任务请回收质控员的 Excel')
    _state(row, DIRECT_EDITABLE)


def _submit(con, row, body, when):
    items = body.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= exchange.MAX_ROSTER:
        raise ValidationError('请提供本份病历全部待送审明细及版本')
    versions = {}
    for entry in items:
        if not isinstance(entry, dict) or set(entry) != {'id', 'revision'}:
            raise ValidationError('请核对本份病历的明细号和版本')
        number = _number(entry['id'])
        if number in versions:
            raise ValidationError('本份病历的明细号重复')
        versions[number] = entry['revision']
    pending = list(_pending(con, row))
    if versions.keys() != {event['id'] for event in pending}:
        raise Conflict('本份病历待送审的明细不齐或已变化，请刷新后逐次核查')
    results = []
    for event in pending:
        _direct(event)
        _version(event, versions[event['id']])
        label = event['event'] or f"明细 #{event['id']}"
        # A returned result still holds the previous answers, not a fresh draft.
        if event['id'] == row['id']:
            answers = body.get('answers')
        elif event['state'] == 'returned':
            raise ValidationError(f'{label} 已退回，请先核对退回意见并暂存')
        else:
            answers = json.loads(event['result']).get('answers', {})
        try:
            result = validate_answers(event, answers, final=True)
        except ValueError as exc:
            raise ValidationError(f"{label} · {exc}") from exc
        results.append((event, result))
    return dict(items=[_write(con, event, when, 'submit', 'submitted', result=dump(result),
                              channel='direct') for event, result in results])


REPLY_FIELDS = ('cause', 'measures', 'proof')


def _reply_comparison(con, row, history):
    """Describe the latest review cycle. No previous content leaves this function."""
    unavailable = dict(status='unavailable', changed=[])
    revision = row['revision']
    if len(history) != revision or len(history) < 2 or history[-1]['action'] != 'reply':
        return unavailable
    previous = history[-2]
    first = previous['action'] == 'rectify'
    if first:
        if row['feedback'] or any(h['action'] in ('reply', 'redo') for h in history[:-1]):
            return unavailable
    elif (previous['action'] != 'redo' or not previous['note'] or previous['note'] != row['feedback']
          or len(history) < 3 or history[-3]['action'] != 'reply'):
        return unavailable

    # Timestamps can coincide. Use this case's consecutive, versioned events only.
    start = revision - (1 if first else 2)
    snapshots = con.execute(
        'SELECT revision, snapshot FROM quality_history WHERE item=? AND revision BETWEEN ? AND ? '
        'ORDER BY revision', (row['id'], start, revision)).fetchall()
    if len(snapshots) != revision - start + 1:
        return unavailable
    try:
        replies = []
        for number, raw in snapshots:
            event = history[number - 1]
            snapshot = json.loads(raw)
            if (event['revision'] != number or snapshot['revision'] != number
                    or snapshot['id'] != row['id'] or snapshot['task'] != row['task']):
                return unavailable
            if event['action'] == 'rectify':
                if snapshot['state'] != 'rectify' or snapshot['response']:
                    return unavailable
                continue
            response = json.loads(snapshot['response'])
            fields = {key: text(response[key], 1200) for key in REPLY_FIELDS}
            if event['action'] == 'redo':
                if (snapshot['state'] != 'rectify' or snapshot['feedback'] != event['note']
                        or fields != replies[0]):
                    return unavailable
            elif snapshot['state'] == 'replied':
                replies.append(fields)
            else:
                return unavailable
        if snapshot['response'] != row['response'] or snapshot['feedback'] != row['feedback']:
            return unavailable
    except (KeyError, TypeError, ValueError, RecursionError):
        return unavailable
    if first:
        return dict(status='first', changed=[])
    return dict(status='compared', changed=[key for key in REPLY_FIELDS
                                           if replies[0][key] != replies[1][key]])


def _review(con, row, action, body, when):
    if action in ('review', 'return', 'rectify'):
        _state(row, ('submitted',))
        result = json.loads(row['result'])
        defect = row['kind'] == 'vte' and result['answers']['conclusion']['status'] == 'yes'
        no_findings = action == 'review' and not (result.get('issues') or defect)
        note = text(body.get('note', ''), 1200, optional=no_findings)
        if action == 'rectify':
            return _write(con, row, when, action, 'rectify', note, request=note, feedback='',
                          deadline=check_date(body.get('deadline')))
        state = 'returned' if action == 'return' else 'closed'
        return _write(con, row, when, action, state, note, feedback=note)
    if action == 'reply':
        _state(row, ('rectify',))
        response = {key: text(body.get(key), 1200) for key in REPLY_FIELDS}
        return _write(con, row, when, action, 'replied', '医务科登记线下回报', response=dump(response))
    if action in ('verify', 'redo'):
        _state(row, ('replied',))
        note = text(body.get('note'), 1200)
        state = 'verified' if action == 'verify' else 'rectify'
        return _write(con, row, when, action, state, note, feedback=note)
    raise ValidationError('不支持的病历质控操作')


def _title(row):
    # Integer IDs alone can recur in another trial or after restoring a backup.
    seed = json.loads(row['settings'])['seed']
    mark = hashlib.sha256(dump([seed, row['inspector']]).encode('utf-8')).hexdigest()[:12]
    return f"任务 {row['task']}-{mark} · {row['title']}"


def _selection(con, ids, *, exporting=False):
    if not isinstance(ids, list) or not 1 <= len(ids) <= exchange.MAX_TASKS:
        raise ValidationError('每份派发表请选择 1 至 100 条明细')
    rows = [_get(con, number) for number in ids]
    selected = set(ids)
    if len(selected) != len(ids):
        raise ValidationError('明细号重复')
    if len({r['inspector'] for r in rows}) != 1:
        raise ValidationError('一份派发表只能包含同一名质控员的任务')
    seen = set()
    for row in rows:
        _supported(row)
        if not row['inspector'] or row['mode'] == 'direct' or row['state'] == 'excluded':
            raise ValidationError('仅外派入选明细可通过 Excel 交接')
        if exporting:
            _state(row, EXCEL_EDITABLE)
        key = row['task'], row['ref']
        if row['state'] in PENDING_SUBMISSION and key not in seen:
            if any(item['id'] not in selected for item in _pending(con, row)):
                raise ValidationError(f"{row['ref']} 须包含本任务下全部待送审事件，请重新选择")
            seen.add(key)
    return rows


def _encode(raw):
    return dict(file=base64.b64encode(raw).decode('ascii'))


def _export(con, ids):
    records = []
    for row in _selection(con, ids, exporting=True):
        records.append(dict(row, title=_title(row), inspector=row['worker'],
                            physician_no=physician_no(json.loads(row['settings']), row['ref']),
                            answers=json.loads(row['result']).get('answers', {})))
    return _encode(exchange.export(records, catalog()))


def _check_assignment(row, entry):
    if row['kind'] == 'running' and entry.get('running80') is not running80(row):
        raise ValidationError('运行病历检查表版本与任务不符，请核对原始派发表')
    assignment = entry['assignment']
    heading = assignment['title']
    # The workbook appends the basis and any return note below the task heading.
    expected = _title(row)
    number = physician_no(json.loads(row['settings']), row['ref'])
    if number:
        expected += '\n主治医师工号  ' + number
    if (not isinstance(heading, str) or not (heading + '\n').startswith(expected + '\n')
            or any(assignment[key] != row[key] for key in ('worker', 'month', 'due'))
            or any(entry[key] != row[key] for key in ('kind', 'ref', 'dept', 'event', 'stage'))):
        raise ValidationError('任务、质控员或病历明细不符，请核对原始派发表')


def _receive(con, body, when, *, confirm):
    encoded = body.get('file')
    if not isinstance(encoded, str) or len(encoded) > 4 * ((exchange.MAX_BYTES + 2) // 3):
        raise ValidationError('请选择 5 MiB 以内的质控派发表')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError('请重新选择原始 Excel 文件') from exc
    parsed = exchange.parse(raw, catalog(), include_assignment=True)
    rows = _selection(con, [entry['id'] for entry in parsed])
    digest = hashlib.sha256(raw).hexdigest()
    preview, updates = [], []
    for row, entry in zip(rows, parsed):
        _check_assignment(row, entry)
        info = {key: row[key] for key in ('id', 'ref', 'event', 'stage', 'revision')}
        info['file'] = digest
        try:
            result = validate_answers(row, entry['answers'], final=True)
        except ValueError as exc:
            info.update(status='invalid', message=str(exc))
        else:
            if (row['state'] not in PENDING_SUBMISSION
                    and json.loads(row['result']).get('answers') == result['answers']):
                info.update(status='same', message='内容相同，跳过')
            elif row['state'] not in EXCEL_EDITABLE or row['revision'] != entry['revision']:
                info.update(status='conflict', message='进度或版本已变化，请重新导出')
            else:
                info.update(status='ready', message='可送审')
                updates.append((row, result))
        preview.append(info)
    if not confirm:
        return dict(preview=preview)
    if body.get('preview') != preview or any(i['status'] not in ('ready', 'same') for i in preview):
        raise Conflict('预览已变化或存在冲突、缺项，整批未导入，请重新核对')
    if not updates:
        raise Conflict('没有新增结果，未重复导入')
    for row, result in updates:
        _write(con, row, when, 'excel', 'submitted', '医务科回收派发表', result=dump(result),
               channel='excel')
    return dict(preview=preview, count=len(updates))


def _monthly(con, period):
    month = text(period, 7)
    check_date(month + '-01')
    def details():
        # A VTE roster can contain 2,000 physician links. Decode it once per task.
        current, settings = None, None
        for row in con.execute(SELECT + ' WHERE t.month=? ORDER BY t.id,c.id', (month,)):
            if row['task'] != current:
                current = row['task']
                settings = json.loads(row['settings'])
            yield summary(row, detail=True, settings=settings)

    empty = con.execute('SELECT * FROM quality_tasks WHERE month=? AND population=0', (month,))
    return _encode(exchange.summary(details(), catalog(), month, empty))


def handle(con, action, b, *, when=None):
    """Called under the authenticated workbench's transaction, never committing here."""
    if not isinstance(b, dict):
        raise ValidationError('请核对病历操作内容')
    when = when or datetime.now().astimezone().isoformat(timespec='seconds')
    if action == 'export':
        return _export(con, b.get('ids'))
    if action in ('preview_excel', 'import_excel'):
        return _receive(con, b, when, confirm=action == 'import_excel')
    if action == 'summary':
        return _monthly(con, b.get('month'))
    row = _get(con, b.get('id'))
    if action == 'detail':
        item = summary(row, detail=True)
        item['history'] = [dict(r) for r in con.execute(
            'SELECT revision,action,at,note FROM quality_history WHERE item=? ORDER BY revision',
            (row['id'],))]
        if row['state'] == 'replied':
            item['replyComparison'] = _reply_comparison(con, row, item['history'])
        return item
    _version(row, b.get('revision'))
    if action in ('draft', 'submit_case'):
        _direct(row)
        _supported(row)
        if action == 'submit_case':
            return _submit(con, row, b, when)
        result = validate_answers(row, b.get('answers'), final=False)
        return _write(con, row, when, 'draft', 'draft', result=dump(result), channel='direct')
    return _review(con, row, action, b, when)
