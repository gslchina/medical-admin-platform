"""Projection and classification of a dated medical view."""
from collections import defaultdict
from datetime import date, timedelta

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
    plans = {
        'returning': activities([row for row in detached if row['person'] in returning_ids]),
        'overdue': activities([row for row in detached if row['current_status'] == '到期未确认']),
        'rotation_ending': dict(selection(row['person'] for row in ending),
                                stage_ids=[row['id'] for row in ending]),
        'rotation_stage_by_person': {row['person']: row['id'] for row in stages if row['person'] in rotating_ids},
    }

    ids_by_bed_group = defaultdict(list)
    for bed in snapshot['beds']:
        ids_by_bed_group[bed['ward'], bed['department']].append(bed['id'])
    groups = [dict(group, bed_ids=ids_by_bed_group[group['ward'], group['department']])
              for group in bed_groups]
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
        'mobile': mobile,
        'other': {'count': max(0, opened['count'] - listed - mobile['count'])},
    }
    return dict(people=people, plans=plans, beds=beds,
                departments=dict(roots=roots, children=children, by_id=per_department))
