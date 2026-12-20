"""Projection and classification of a dated medical view."""
from collections import defaultdict
from datetime import date, datetime, timedelta

from .schema import MOBILE, SCHEMAS, department_scope_ids, is_business_department, is_employed


GRADE_LEVELS = tuple(next(field['options'] for field in SCHEMAS['people']['fields']
                          if field['key'] == 'grade'))
DETACHED = ('进行中', '到期未确认')
ACTIVITY_KINDS = ('请假', '进修', '培训', '外派', '其他')


def grade_bucket(value):
    """Preserve the five exact registered grades and group all other values as missing."""
    return value if value in GRADE_LEVELS else '待补充'


def selection(ids):
    ids = list(dict.fromkeys(ids))
    return {'count': len(ids), 'ids': ids}


def personnel(rows):
    return selection(row['id'] for row in rows)


def activities(rows):
    return dict(selection(row['person'] for row in rows),
                activity_ids=[row['id'] for row in rows])


def bed_selection(groups):
    return {
        'count': sum(group['count'] for group in groups),
        'ids': list(dict.fromkeys(bed for group in groups for bed in group['bed_ids'])),
        'group_keys': [[group['ward'], group['department']] for group in groups],
    }


def grade_selections(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[grade_bucket(row.get('grade'))].append(row['id'])
    return {grade: selection(grouped[grade]) for grade in (*GRADE_LEVELS, '待补充')}


def medical_metrics(snapshot, at, bed_groups):
    """Project membership and counts from one serialized, dated Store.view snapshot."""
    live = [p for p in snapshot['people'] if is_employed(p)]
    live_by_id = {p['id']: p for p in live}
    on_duty = [p for p in live if not p['off_duty']]
    rotating = [p for p in live if p['rotation_label'] == '轮转']
    rotating_ids = {p['id'] for p in rotating}
    stages = [row for row in snapshot['rotations']
              if row['person'] in live_by_id and row['status'] == '有效' and row['start'] <= at <= row['end']]
    cutoff = (date.fromisoformat(at) + timedelta(days=30)).isoformat()
    detached = [row for row in snapshot['activities']
                if row['person'] in live_by_id and row['off_duty'] == '脱岗' and row['current_status'] in DETACHED]
    returning_ids = {p['id'] for p in live if p['off_duty'] and at <= p['return_expected'] <= cutoff}
    study_ids = {row['person'] for row in detached if row['kind'] == '进修'}
    ending = [row for row in stages if row['end'] <= cutoff]
    doctors = personnel(p for p in live if p['category'] == '医生')
    technicians = personnel(p for p in live if p['category'] == '医技')
    people = {
        'employed': personnel(live),
        'rehired': personnel(p for p in live if p['status'] == '退休返聘'),
        'doctors': doctors,
        'technicians': technicians,
        'composition': dict(doctors=doctors['count'], technicians=technicians['count'], denominator=len(live)),
        'on_duty': personnel(on_duty),
        'off_duty': personnel(p for p in live if p['off_duty']),
        'rotating': personnel(rotating),
        'on_duty_rotating': personnel(p for p in rotating if not p['off_duty']),
        'pending': personnel(p for p in live if p['rotation_label'] and p['rotation_label'] != '轮转'),
        'grades': grade_selections(live),
    }
    notice_end = (date.fromisoformat(at) + timedelta(days=7)).isoformat()
    reasons = defaultdict(dict)
    for person in live:
        if person['id'] in returning_ids and person['return_expected'] <= notice_end:
            reasons[person['id']]['returning'] = person['return_expected']
    for row in ending:
        if row['end'] <= notice_end:
            reasons[row['person']]['rotation_ending'] = row['end']
    for row in detached:
        if row['current_status'] == '到期未确认':
            reasons[row['person']].setdefault('overdue', []).append(row['id'])
    plans = {
        'reminders': dict(selection(reasons), reasons=dict(reasons), end=notice_end),
        'returning': activities([row for row in detached if row['person'] in returning_ids]),
        'overdue': activities([row for row in detached if row['current_status'] == '到期未确认']),
        'rotation_ending': dict(selection(row['person'] for row in ending),
                                stage_ids=[row['id'] for row in ending]),
        'rotation_stage_by_person': {row['person']: row['id'] for row in stages if row['person'] in rotating_ids},
    }

    ids_by_bed_group = defaultdict(list)
    by_ward = defaultdict(lambda: {'count': 0, 'registered_bed_ids': []})
    for bed in snapshot['beds']:
        ids_by_bed_group[bed['ward'], bed['department']].append(bed['id'])
        by_ward[bed['ward']]['registered_bed_ids'].append(bed['id'])
    groups = [dict(group, bed_ids=ids_by_bed_group[group['ward'], group['department']])
              for group in bed_groups]
    for group in groups:
        by_ward[group['ward']]['count'] += group['count']
    departments = {row['id']: row for row in snapshot['departments']}
    enabled = [d for d in departments.values()
               if d['status'] == '启用' and is_business_department(d, departments)]
    roots = selection(d['id'] for d in enabled if not d.get('parent'))
    children = selection(d['id'] for d in enabled if d.get('parent'))
    per_department = {}
    for dept_id in departments:
        scope = department_scope_ids(departments, dept_id)
        members = [p for p in live if p['current_department'] in scope]
        member_ids = {p['id'] for p in members}
        member_activities = [row for row in detached if row['person'] in member_ids]
        per_department[dept_id] = {
            'scope_ids': [key for key in departments if key in scope],
            'members': personnel(members),
            'doctors': personnel(p for p in members if p['category'] == '医生'),
            'technicians': personnel(p for p in members if p['category'] == '医技'),
            'direct_members': personnel(p for p in members if p['current_department'] == dept_id),
            'on_duty': personnel(p for p in members if not p['off_duty']),
            'off_duty': personnel(p for p in members if p['off_duty']),
            'rotating': personnel(p for p in members if p['rotation_label'] == '轮转'),
            'pending_rotation': personnel(p for p in members if p['rotation_label'] == '到期待处理'),
            'rehired': personnel(p for p in members if p['status'] == '退休返聘'),
            'grades': grade_selections(members),
            'study': personnel(p for p in live if p['department'] in scope and p['id'] in study_ids),
            'off_duty_by_kind': {kind: activities([row for row in member_activities if row['kind'] == kind])
                                 for kind in ACTIVITY_KINDS},
            'beds': bed_selection([group for group in groups if group['department'] in scope]),
        }
    opened = bed_selection(groups)
    mobile = bed_selection([group for group in groups if group['department'] == MOBILE])
    listed = sum(per_department[dept]['beds']['count'] for dept in roots['ids'])
    beds = {
        'open': opened,
        'approved': sum(row['approved_beds'] for row in snapshot['settings']),
        'groups': groups,
        'by_ward': dict(by_ward),
        'mobile': mobile,
        'other': {'count': max(0, opened['count'] - listed - mobile['count'])},
    }
    return dict(people=people, plans=plans, beds=beds,
                departments=dict(roots=roots, children=children, by_id=per_department))


def _office_due_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _office_local_date(value, local_time):
    try:
        when = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if when.utcoffset() is not None:
        try:
            when = local_time(when)
        except (OverflowError, OSError, ValueError):
            return None
    return when.date()


def office_work_item_metrics(items, creation_dates, *, today, start, end, local_time, owner=None):
    """Select current office work items and report facts for an inclusive local date range."""
    if start > end:
        raise ValueError('Report start must be on or before the end')

    unique_items = {}
    for item in items:
        if item.get('kind') != 'memos':
            unique_items.setdefault(item['id'], item)

    week_start = today - timedelta(days=today.weekday())
    pending, due_this_week, overdue, completed_this_month = [], [], [], []
    started, completed, eligible, on_time, collections = [], [], [], [], []
    missing_creation_count = 0
    progress = {}

    for item_id, item in unique_items.items():
        if owner is not None and (item.get('owner') or '') != owner:
            continue

        creation_date = _office_local_date(creation_dates.get(item_id), local_time)
        if creation_date is None:
            missing_creation_count += 1
        elif start <= creation_date <= end:
            started.append(item_id)

        for index, note in enumerate(item.get('notes') or []):
            day = _office_local_date(note.get('at'), local_time)
            if day is not None and start <= day <= end:
                progress.setdefault(item_id, []).append(index)

        due_date = _office_due_date(item.get('date'))
        raw_targets = item.get('targets')
        targets = {target for target in raw_targets if isinstance(target, str) and target} \
            if isinstance(raw_targets, list) else set()

        if item.get('status') != '已完成':
            pending.append(item_id)
            if due_date is not None and 0 <= (due_date - week_start).days < 7:
                due_this_week.append(item_id)
            if due_date is not None and due_date < today:
                overdue.append(item_id)
        else:
            completion_date = _office_local_date(item.get('completed_at'), local_time)
            if completion_date is not None:
                if (completion_date.year, completion_date.month) == (today.year, today.month):
                    completed_this_month.append(item_id)
                if start <= completion_date <= end:
                    completed.append(item_id)
                    if due_date is not None:
                        eligible.append(item_id)
                        if completion_date <= due_date:
                            on_time.append(item_id)

        if due_date is not None and start <= due_date <= end and len(targets) >= 2:
            raw_received = item.get('received')
            received = raw_received if isinstance(raw_received, dict) else {}
            receipt_dates = (_office_local_date(received.get(target), local_time) for target in targets)
            received_count = sum(1 for day in receipt_dates if day is not None and day <= end)
            collections.append({'id': item_id, 'received': received_count, 'expected': len(targets)})

    response_rate = None
    if collections:
        response_rate = sum(row['received'] / row['expected'] for row in collections) / len(collections)
    base_ids = set(started) | set(completed) | {row['id'] for row in collections}
    return {
        'kpis': {
            'pending': selection(pending),
            'due_this_week': selection(due_this_week),
            'overdue': selection(overdue),
            'completed_this_month': selection(completed_this_month),
        },
        'indicators': {
            'started': selection(started),
            'completed': selection(completed),
            'on_time_rate': {
                'rate': len(on_time) / len(eligible) if eligible else None,
                'eligible_ids': eligible,
                'on_time_ids': on_time,
            },
            'response_rate': {'rate': response_rate, 'collections': collections},
        },
        'detail_ids': sorted(base_ids | set(progress)),
        'progress_only_ids': sorted(set(progress) - base_ids),
        'period_notes': progress,
        'missing_creation_count': missing_creation_count,
    }


def training_activity(item, start='', end=''):
    """Department totals cover the whole period. Never apportion a partial return by day."""
    department = item['kind'] == 'department'
    overlap = department and (not start or item['start'] <= end and item['end'] >= start)
    base = overlap and (not start or start <= item['start'] and item['end'] <= end)
    events, visits = (item['events'], item['visits']) if base else (0, 0)
    attendees, pending, planned, included = set(), [], [], []
    complete = 0
    for session in item['sessions']:
        if not session['date']:
            planned.append(session['id'])
            continue
        if start and not start <= session['date'] <= end:
            continue
        if session['coverage'] == '待核':
            pending.append(session['id'])
            continue
        if not department or session['coverage'] == '未含':
            events += 1
            visits += session['count']
        elif not base:
            continue
        included.append(session['id'])
        attendees.update(session['people'])
        if session['count'] == len(session['people']):
            complete += 1
    return dict(events=events, visits=visits, attendees=sorted(attendees), incomplete=events-complete,
                planned=planned, pending=pending, included=included, partial=bool(overlap and not base))


def training_metrics(item, files):
    result = training_activity(item)
    expected, attendees = set(item['expected']), set(result['attendees'])
    covered = attendees & expected if expected else attendees
    absent = expected - attendees
    reviews = item['reviews']
    current = {}
    for attempt in item['attempts']:
        key = (attempt['person'], attempt['subject'])
        if key not in current or attempt['date'] >= current[key]['date']:
            current[key] = attempt
    untested, retake, subjects = set(), set(), []
    for subject in item['subjects']:
        group = dict(subject=subject, passed=[], retake=[], untested=[])
        for person in sorted(covered):
            if subject not in item['exceptions'].get(person, item['subjects']):
                continue
            score = current.get((person,subject))
            if not score:
                group['untested'].append(person)
                untested.add(person)
            elif score['result'] == '合格':
                group['passed'].append(person)
            else:
                group['retake'].append(person)
                retake.add(person)
        subjects.append(group)
    provided = {(f['session'], f['slot']) for f in files}
    required = [('', slot) for slot in item['materials']]
    required += [(s['id'], slot) for s in item['sessions'] if s['date'] for slot in item['session_materials']]
    result.update(
        covered=sorted(covered), guests=sorted(attendees-covered),
        check=sorted(p for p in absent if not reviews.get(p)),
        makeup=sorted(p for p in absent if reviews.get(p)=='需补训'),
        leave=sorted(p for p in absent if reviews.get(p)=='请假'),
        untested=sorted(untested), retake=sorted(retake), completed=sorted(covered-untested-retake),
        subjects=subjects, missing=[dict(session=s,slot=k) for s,k in required if (s,k) not in provided],
        report_pending=item['report_required'] and not item['reported'])
    return result


def training_period(items, start, end):
    """Attendance uses event dates. Assessments use the last result per task/person/subject in the period."""
    rows, partial, pending, subjects = [], [], [], {}
    attendees = set()
    for item in items:
        stats = training_activity(item, start, end)
        latest = {}
        for attempt in item['attempts']:
            if start <= attempt['date'] <= end:
                key = (attempt['person'], attempt['subject'])
                if key not in latest or latest[key]['date'] <= attempt['date']:
                    latest[key] = attempt
        if not (stats['events'] or stats['partial'] or stats['pending'] or latest
                or item['kind']=='department' and start <= item['start'] <= item['end'] <= end):
            continue
        for (_,subject), attempt in latest.items():
            counts = subjects.setdefault(subject, dict(subject=subject, passed=0, failed=0))
            counts['passed' if attempt['result']=='合格' else 'failed'] += 1
        if stats['partial']:
            partial.append(item['id'])
        pending.extend(stats['pending'])
        attendees.update(stats['attendees'])
        rows.append(dict(id=item['id'], title=item['title'], department=item['department'],
                         issues=item['issues'], follow_up=item['follow_up'], **stats))
    return dict(start=start, end=end, items=rows, attendees=sorted(attendees),
                events=sum(r['events'] for r in rows), visits=sum(r['visits'] for r in rows),
                incomplete=sum(r['incomplete'] for r in rows), subjects=list(subjects.values()),
                pending=pending, partial=partial)


def consultation_status(row, files):
    """Track proof independently of the decision, attendance and report dates."""
    have = {(f['partner'], f['slot']) for f in files}
    missing = []
    if row['kind'] == 'MDT' and row['status'] == '已举行' and not row['archived']:
        missing.append('会诊资料待归档')
    for hospital in row['partners']:
        for slot in ('邀请证明', hospital['method']+'审批原档'):
            if (hospital['id'], slot) not in have:
                missing.append(hospital['hospital']+' · '+slot)
    reports = [d['person'] for d in row['doctors'] if row['status']=='已举行'
               and not (d['returned'] and d['department_report'] and d['office_report'])]
    return dict(missing=missing, reports_due=reports)


def consultation_month(rows, month):
    """An MDT with guest hospitals belongs to two subsets but to one overall event."""
    ids = {key: [] for key in ('held','mdt','cases','incoming','outgoing','pending','cancelled','missing')}
    counts_by_department = {}
    case_indices = {}
    for row in rows:
        held = row['status']=='已举行'
        if (row['actual'] if held else row['planned'])[:7] != month:
            continue
        key = row['id']
        if row['missing']:
            ids['missing'].append(key)
        if not held:
            ids['cancelled' if row['status']=='已取消' else 'pending'].append(key)
            continue
        ids['held'].append(key)
        group = counts_by_department.setdefault(row['department'], dict(held=0,mdt=0,cases=0,incoming=0,outgoing=0))
        group['held'] += 1
        if row['kind']=='MDT':
            ids['mdt'].append(key)
            group['mdt'] += 1
            discussed = [i for i,case in enumerate(row['cases']) if case['discussed']]
            if discussed:
                ids['cases'].append(key)
                case_indices[key] = discussed
            group['cases'] += len(discussed)
        if row['partners']:
            direction = 'outgoing' if row['kind']=='本院外出' else 'incoming'
            ids[direction].append(key)
            group[direction] += 1
    counts = {label:len(keys) for label,keys in ids.items()}
    counts['cases'] = sum(map(len,case_indices.values()))
    return dict(month=month,counts=counts,ids=ids,case_indices=case_indices,departments=counts_by_department)
