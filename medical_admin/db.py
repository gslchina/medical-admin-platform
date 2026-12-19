import calendar
from .metrics import medical_metrics
from collections import Counter
import json
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from .schema import is_employed, SCHEMAS, UNASSIGNED, MOBILE, department_leader_scope_ids

class ClosingConnection(sqlite3.Connection):
    """Keep SQLite transaction semantics and release file handles at scope exit."""
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()

class ValidationError(ValueError):
    pass

class Conflict(ValidationError):
    pass

def iso(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise ValidationError('请填写有效日期（YYYY-MM-DD）')

def add_months(value, months):
    d = date.fromisoformat(value)
    m = d.month - 1 + months
    y = d.year + m // 12
    return date(y, m % 12 + 1, min(d.day, calendar.monthrange(y, m % 12 + 1)[1])).isoformat()

class Store:
    def __init__(self, path, *, clock=None, offset=None):
        self._clock = clock
        self._offset = offset
        self.rotate_building_migration_confirmation()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            existing = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
            version = c.execute("SELECT value FROM meta WHERE key='schema'").fetchone() if existing else None
            if existing and (not version or version[0] not in ('1', '2', '3', '4', '5')):
                raise ValidationError('数据库版本不支持，请勿使用旧程序打开较新的资料')
            if version and version[0] in ('1', '2', '3'):
                # Preserve the complete old database before changing even its metadata.
                upgrade_time = self.local_now()
                folder = self.path.parent/'backups'
                folder.mkdir(exist_ok=True)
                target = folder/('before-schema-'+version[0]+'-to-4-'+upgrade_time.strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
                with sqlite3.connect(target, factory=ClosingConnection) as dest:
                    c.backup(dest)
            c.executescript('''
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            INSERT OR IGNORE INTO meta VALUES('schema','4');
            CREATE TABLE IF NOT EXISTS versions(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL,
                id TEXT NOT NULL, effective TEXT NOT NULL, payload TEXT NOT NULL,
                created TEXT NOT NULL, reason TEXT NOT NULL, batch TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS version_lookup ON versions(entity,id,effective,seq);
            CREATE TABLE IF NOT EXISTS audit(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL,
                action TEXT NOT NULL, detail TEXT NOT NULL);
            ''')
            if version and version[0] in ('1', '2', '3'):
                c.execute("UPDATE meta SET value='4' WHERE key='schema'")
                c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                          (upgrade_time.isoformat(timespec='seconds'),'升级数据版本',version[0]+' → 4；保留原始版本，支持楼幢、机动床位、科室层级和通讯录联系人'))
    def local_time(self, instant):
        """Convert an aware instant using this machine's offset at that instant."""
        if instant.utcoffset() is None:
            raise ValueError('The timestamp clock must supply an aware instant')
        if self._offset is None:
            return instant.astimezone()
        utc = instant.astimezone(timezone.utc)
        return utc.astimezone(timezone(self._offset(utc)))

    def local_now(self):
        instant = self._clock() if self._clock is not None else datetime.now(timezone.utc)
        return self.local_time(instant)

    def timestamp(self):
        return self.local_now().isoformat(timespec='seconds')

    def connect(self):
        c = sqlite3.connect(self.path, timeout=10, factory=ClosingConnection)
        c.row_factory = sqlite3.Row
        return c
    def rotate_building_migration_confirmation(self):
        self._building_migration_key = secrets.token_bytes(32)

    def preview_building_migration(self, mappings):
        from .migrations import preview_building_migration
        return preview_building_migration(self, mappings)

    def migrate_buildings(self, mappings, confirmation, *, folder=None):
        from .migrations import migrate_buildings
        return migrate_buildings(self, mappings, confirmation, folder=folder)

    def schema_version(self, c):
        return c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0]

    def revision(self, c):
        return c.execute("SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name='audit'),0)").fetchone()[0]
    def snapshot(self, c, at, *, entities=None):
        at = iso(at)
        out = {k: {} for k in (SCHEMAS if entities is None else entities)}
        sql = 'SELECT * FROM versions WHERE effective<=?'
        parameters = (at,)
        if entities is not None:
            sql += ' AND entity IN (' + ','.join('?' for _ in entities) + ')'
            parameters += tuple(entities)
        rows = c.execute(sql + ' ORDER BY effective,seq', parameters)
        for row in rows:
            data = json.loads(row['payload'])
            out[row['entity']][row['id']] = dict(data, id=row['id'], effective=row['effective'], seq=row['seq'])
        return out
    @staticmethod
    def _display_ward(ward, buildings):
        building_id = ward['building']
        building = buildings.get(building_id)
        if not building:
            raise ValidationError('楼幢不存在或尚未生效')
        return dict(ward, building=building['name'], building_id=building_id)

    def _display_snapshot(self, c, at):
        state = self.snapshot(c, at)
        if self.schema_version(c) == '5':
            state['wards'] = {identifier: self._display_ward(ward, state['buildings'])
                              for identifier, ward in state['wards'].items()}
        return state

    def current(self, at):
        with self.connect() as c:
            c.execute('BEGIN')
            return self._display_snapshot(c, at)

    def normalize(self, entity, payload, allow_legacy=False):
        if entity not in SCHEMAS or not isinstance(payload, dict):
            raise ValidationError('未知资料类型')
        out = {}
        for field in SCHEMAS[entity]['fields']:
            key = field['key']
            value = str(payload.get(key, '床位明细' if key=='count_mode' else '')).strip()
            legacy_field = allow_legacy and entity == 'people' and key in ('department','position')
            if field['required'] and not value and not legacy_field:
                raise ValidationError(field['label'] + '不能为空')
            if len(value) > 10000:
                raise ValidationError(field['label'] + '内容过长')
            if value and field['kind'] == 'select' and value not in field['options']:
                raise ValidationError(field['label'] + '选项无效')
            if value and field['kind'] == 'date':
                value = iso(value)
            if field['kind'] == 'number':
                try:
                    value = int(value)
                    if value < 0: raise ValueError()
                except ValueError:
                    raise ValidationError(field['label'] + '应为非负整数')
            out[key] = value
        if entity == 'people' and out['rotation_start'] and not out['rotation_end']:
            months = {'本科':12, '硕士研究生':6}.get(out['education'])
            if months:
                # Inclusive end: period ends the day before its anniversary.
                from datetime import timedelta
                out['rotation_end'] = (date.fromisoformat(add_months(out['rotation_start'], months)) - timedelta(days=1)).isoformat()
        if entity == 'departments' and out['name'] == '未定科':
            raise ValidationError('“未定科”是人员归属选项，请勿建立同名科室')
        if entity == 'people' and out['rotation_start'] and out['rotation_end'] and out['rotation_end'] < out['rotation_start']:
            raise ValidationError('计划结束日期不能早于轮转开始日期')
        if entity == 'contacts':
            if out['person'] and (out['phone'] or out['short_phone']):
                raise ValidationError('关联人员的手机号和短号请在人员档案维护；本条可填写其他号码')
            if not any(out[k] for k in ('person','phone','short_phone','extra')):
                raise ValidationError('请至少填写一种联系方式')
        if entity == 'rotations' and out['end'] < out['start']:
            raise ValidationError('轮转结束日期不能早于开始日期')
        if entity == 'activities':
            if out['end'] < out['start']:
                raise ValidationError('预计结束日期不能早于开始日期')
            if out['returned'] and out['returned'] < out['start']:
                raise ValidationError('实际返回日期不能早于开始日期')
        return out
    @staticmethod
    def valid_ward_floor(floor, max_floors):
        floor = str(floor).removesuffix('层')
        try:
            return floor.isdecimal() and 1 <= int(floor) <= max_floors
        except ValueError:
            return False

    def validate_state(self, state, at, schema_version='4'):
        for entity, key in [('buildings','name'),('departments','name'),('people','employee_no'),('wards','name'),('beds','number')]:
            seen = set()
            for row in state[entity].values():
                val = row[key]
                if entity=='beds':
                    ward=state['wards'].get(row['ward'],{})
                    val=(ward.get('building',''),val)
                if val in seen:
                    raise ValidationError(f'{at}：{SCHEMAS[entity]["label"]}的{key}重复：{val}')
                seen.add(val)
        buildings = state['buildings']
        if schema_version != '5':
            buildings = {row['name']: row for row in buildings.values()}
        for building in buildings.values():
            if not 1 <= building['floors'] <= 200:
                raise ValidationError('楼层数须为1至200')
        for ward in state['wards'].values():
            building = buildings.get(ward['building'])
            if not building and schema_version == '5':
                raise ValidationError(f'{at}：楼幢不存在或尚未生效')
            if building:
                if not self.valid_ward_floor(ward['floor'], building['floors']):
                    raise ValidationError('病区楼层超出所选楼幢范围')
                if ward['status']=='启用' and building['status']!='启用':
                    raise ValidationError('楼幢仍有关联的启用病区，不能停用')
        allocation_keys = set()
        for row in state['allocations'].values():
            key = (row['ward'], row['department'])
            if key in allocation_keys: raise ValidationError('同一病区、科室不能重复登记分配数量，请修改已有记录')
            allocation_keys.add(key)
        if len(state['settings']) > 1:
            raise ValidationError('全院核定床位只保留一份档案，请修改已有记录')
        for entity, rows in state.items():
            for row in rows.values():
                for field in SCHEMAS[entity]['fields']:
                    if field['kind'] == 'ref' and row.get(field['key']):
                        if entity == 'people' and field['key'] == 'department' and row['department'] == UNASSIGNED:
                            continue
                        if entity in ('allocations','beds') and field['key']=='department' and row['department']==MOBILE:
                            continue
                        target = state[field['options']].get(row[field['key']])
                        if not target:
                            raise ValidationError(f'{at}：{field["label"]}不存在或尚未生效')
                        active_link = row.get('status') not in ('取消','停用','离职','退休')
                        if entity == 'rotations' and row['end'] < at:
                            active_link = False
                        if active_link and target.get('status') == '停用':
                            raise ValidationError(f'{at}：{field["label"]}已停用，请先处理关联记录')
        for department in state['departments'].values():
            parent_id = department.get('parent', '')
            if parent_id:
                parent = state['departments'][parent_id]
                if parent_id == department['id'] or parent.get('parent'):
                    raise ValidationError('上级科室须为一级科室，不能关联自身、形成循环或建立三级科室')
        for d in state['departments'].values():
            if d['status'] == '启用' and d['director']:
                p = state['people'][d['director']]
                if not is_employed(p) or p['department'] not in department_leader_scope_ids(state['departments'],d['id']):
                    raise ValidationError('负责人必须在职且正式归属本科室、下级科室或直属上级科室；离职、退休或调出任职范围前请先调整负责人关联')
        grouped = {}
        for r in state['rotations'].values():
            if r['status'] == '取消': continue
            p = state['people'][r['person']]
            if r['end'] >= at and not is_employed(p):
                raise ValidationError('离职或退休前，请取消尚未结束的轮转安排')
            if p['completed_date'] and r['end'] >= p['completed_date']:
                raise ValidationError('定科前请将轮转阶段结束日期调整到定科前一天')
            grouped.setdefault(r['person'], []).append(r)
        for rows in grouped.values():
            rows.sort(key=lambda r:r['start'])
            for a,b in zip(rows, rows[1:]):
                if b['start'] <= a['end']:
                    raise ValidationError('同一人员的轮转阶段日期重叠（起止日期均包含当天）')
        for activity in state['activities'].values():
            self.normalize('activities', activity)
            if (activity['status'] == '有效' and (not activity['returned'] or activity['returned'] > at)
                    and not is_employed(state['people'][activity['person']])):
                raise ValidationError('离职或退休前，请先结束或取消未完成的人员安排记录')
    def _save_ward_building_ids(self, c, choices):
        buildings_by_date = {}
        for seq, effective, payload, provided_id, provided_name in choices:
            if effective not in buildings_by_date:
                buildings_by_date[effective] = self.snapshot(c, effective)['buildings']
            buildings = buildings_by_date[effective]
            if provided_id:
                building = buildings.get(provided_id)
            else:
                building = next((row for row in buildings.values() if row['name'] == provided_name), None)
            if not building or (provided_name and building['name'] != provided_name):
                raise ValidationError(f'{effective}：楼幢名称和 ID 未找到对应的已生效楼幢')
            payload['building'] = building['id']
            c.execute('UPDATE versions SET payload=? WHERE seq=?',
                      (json.dumps(payload, ensure_ascii=False), seq))

    def apply(self, changes, revision=None, reason='手动维护', dry_run=False, batch=None):
        if not isinstance(changes, list) or not changes or len(changes)>5000:
            raise ValidationError('每批需包含 1–5000 条记录')
        batch = batch or str(uuid.uuid4())
        c = self.connect()
        try:
            c.execute('BEGIN IMMEDIATE')
            if revision is not None and self.revision(c) != revision:
                raise Conflict('数据已变化，请刷新后重试，避免覆盖其他窗口的修改')
            created = self.timestamp()
            schema_version = self.schema_version(c)
            ids = []
            touched = set()
            ward_choices = []
            for change in changes:
                entity = change['entity']
                record_id = change.get('id') or str(uuid.uuid4())
                if (entity,record_id) in touched:
                    raise ValidationError('同一批次中不能重复修改同一条记录')
                touched.add((entity,record_id))
                existing = c.execute('SELECT 1 FROM versions WHERE entity=? AND id=?',(entity,record_id)).fetchone()
                if change.get('id') and not existing:
                    raise ValidationError('记录不存在，请刷新')
                effective = iso(change['effective'])
                data = change['data']
                use_building_id = schema_version == '5' and entity == 'wards'
                supplied_building_id = None
                has_building_name = True
                if use_building_id and isinstance(data, dict) and 'building_id' in data:
                    supplied_building_id = data['building_id']
                    if not isinstance(supplied_building_id, str) or not supplied_building_id.strip():
                        raise ValidationError('楼幢 ID 无效')
                    supplied_building_id = supplied_building_id.strip()
                    has_building_name = bool(str(data.get('building') or '').strip())
                    if not has_building_name:
                        data = dict(data, building=supplied_building_id)
                payload = self.normalize(entity, data)
                before = self.snapshot(c,effective) if entity in ('departments','wards') else None
                previous_row = c.execute('SELECT payload FROM versions WHERE entity=? AND id=? AND effective<=? ORDER BY effective DESC,seq DESC LIMIT 1',(entity,record_id,effective)).fetchone()
                previous = json.loads(previous_row['payload']) if previous_row else None
                if entity=='buildings' and previous and payload['name']!=previous['name']:
                    pending_seqs = {choice[0] for choice in ward_choices}
                    linked = c.execute("SELECT seq,payload FROM versions WHERE entity='wards'")
                    reference = record_id if schema_version == '5' else previous['name']
                    if any(json.loads(row['payload']).get('building') == reference
                           for row in linked if row['seq'] not in pending_seqs):
                        raise ValidationError('楼幢已有病区历史引用，名称不能直接修改；可维护别称')
                if entity=='wards' and previous and previous.get('count_mode')=='数量台账' and payload['count_mode']=='床位明细':
                    allocations=self.bed_summary(before)
                    if any(x['ward']==record_id and x['quantity']!=x['detail'] for x in allocations):
                        raise ValidationError('该病区数量台账与床位明细不一致，请在分配汇总核对差额后再切换')
                if entity=='people' and payload['completed_date'] and (not previous or previous['completed_date']!=payload['completed_date']):
                    if payload['department'] in ('',UNASSIGNED) or payload['completed_date']>effective:
                        raise ValidationError('正式定科必须选择科室，正式定科日期不能晚于本次生效日期')
                if entity=='activities' and payload['returned'] and (not previous or previous['returned']!=payload['returned']):
                    if effective!=payload['returned']:
                        raise ValidationError('登记返回的生效日期应与实际返回日期一致')
                inserted = c.execute('INSERT INTO versions(entity,id,effective,payload,created,reason,batch) VALUES(?,?,?,?,?,?,?)',
                    (entity,record_id,effective,json.dumps(payload,ensure_ascii=False),created,reason,batch))
                if use_building_id:
                    supplied_building_name = payload['building'] if has_building_name else None
                    ward_choices.append((inserted.lastrowid, effective, payload, supplied_building_id, supplied_building_name))
                ids.append(record_id)
            # Resolve references after all versions in this batch are visible, irrespective of input order.
            self._save_ward_building_ids(c, ward_choices)
            # Validate every boundary, including future records, so retroactive edits cannot corrupt links.
            boundaries = [r[0] for r in c.execute('SELECT DISTINCT effective FROM versions ORDER BY effective')]
            for boundary in boundaries:
                self.validate_state(self.snapshot(c,boundary), boundary, schema_version)
            c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)', (created,'保存', json.dumps(dict(batch=batch,count=len(changes),reason=reason),ensure_ascii=False)))
            revision = self.revision(c)
            if dry_run: c.rollback()
            else: c.commit()
            return dict(ids=ids,batch=batch,revision=revision)
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()
    @staticmethod
    def people_with_placements(snapshot, at):
        people = []
        rotations = {}
        for stage in snapshot['rotations'].values():
            if stage['status']=='有效':
                rotations.setdefault(stage['person'],[]).append(stage)
        for stages in rotations.values():
            stages.sort(key=lambda stage:stage['start'])
        for raw in snapshot['people'].values():
            p = dict(raw)
            p['current_department'] = '' if p['department'] == UNASSIGNED else p['department']
            p['rotation_label'] = ''
            if not p['completed_date'] or at < p['completed_date']:
                stages = rotations.get(p['id'],())
                active = next((r for r in stages if r['start']<=at<=r['end']),None)
                if active and is_employed(p):
                    p['current_department'] = active['department']
                    p['rotation_label'] = '轮转'
                elif not p['current_department'] and is_employed(p):
                    past = [r for r in stages if r['end']<at]
                    future = [r for r in stages if r['start']>at]
                    if past and not future:
                        p['current_department'] = past[-1]['department']
                        p['rotation_label'] = '到期待处理'
                    else: p['rotation_label']='待安排'
            people.append(p)
        return people

    def view(self, at):
        with self.connect() as c:
            c.execute('BEGIN')
            s = self._display_snapshot(c, at)
            rev = self.revision(c)
            earliest = c.execute('SELECT MIN(effective) FROM versions').fetchone()[0]
        people = self.people_with_placements(s, at)
        # Expected end is inclusive. Return day is the first day back on duty.
        activities = list(s['activities'].values())
        for activity in activities:
            activity['current_status'] = self.activity_status(activity, at)
        for p in people:
            active = [a for a in activities if a['person'] == p['id'] and a['current_status'] in ('进行中','到期未确认')]
            p['activity_ids'] = [a['id'] for a in active]
            p['activity_labels'] = list(dict.fromkeys('到期未确认' if a['current_status']=='到期未确认' else a['kind']+'中' for a in active))
            p['off_duty'] = is_employed(p) and any(a['off_duty']=='脱岗' for a in active)
            detached = [a for a in active if a['off_duty']=='脱岗']
            p['return_expected'] = max((a['end'] for a in detached),default='') if not any(a['current_status']=='到期未确认' for a in detached) else ''
            p['needs_completion'] = not p['department']
        s['people'] = {p['id']:p for p in people}
        allocations = self.bed_summary(s, enabled_only=True)
        data = {key: list(rows.values()) for key, rows in s.items()}
        projection = medical_metrics(data, at, allocations)
        by_department = projection['departments']['by_id']
        bed_groups = {(group['ward'], group['department']): group for group in allocations}
        wards = s['wards']
        for d in data['departments']:
            department_id = d['id']
            counts = by_department[department_id]
            d['scope_department_ids'] = counts['scope_ids']
            d['leader_scope_department_ids'] = list(department_leader_scope_ids(s['departments'], department_id))
            d['direct_people_count'] = counts['direct_members']['count']
            d['leader_candidate_ids'] = [
                p['id'] for p in people if is_employed(p) and p['department'] == department_id
                and any(role.strip() in ('科主任','组长','副主任','负责人') for role in p['position'].replace('；',';').split(';'))
            ]
            d['child_department_count'] = sum(child.get('parent') == department_id for child in data['departments'])
            d['study_person_ids'] = counts['study']['ids']
            d['study_count'] = counts['study']['count']
            d['people_count'] = counts['members']['count']
            d['rotation_count'] = counts['rotating']['count']
            d['pending_rotation_count'] = counts['pending_rotation']['count']
            locations = (wards[ward]['building'] + ' / ' + wards[ward]['floor']
                         for ward, dept in counts['beds']['group_keys'] if bed_groups[ward, dept]['count'])
            d['inpatient_locations'] = list(dict.fromkeys(locations))
            d['bed_count'] = counts['beds']['count']
            d['off_duty_count'] = counts['off_duty']['count']
            d['off_duty_kind_counts'] = {kind: group['count'] for kind, group in counts['off_duty_by_kind'].items()
                                         if group['count']}
            d['on_duty_count'] = counts['on_duty']['count']

        staff, plans, departments, beds = (projection[key] for key in ('people', 'plans', 'departments', 'beds'))
        stats = dict(people=staff['employed']['count'], rehired=staff['rehired']['count'],
                     doctors=staff['doctors']['count'], technicians=staff['technicians']['count'],
                     departments=departments['roots']['count'], department_children=departments['children']['count'],
                     beds=beds['open']['count'], approved=beds['approved'], rotating=staff['rotating']['count'],
                     pending=staff['pending']['count'], off_duty=staff['off_duty']['count'],
                     returning=plans['returning']['count'], overdue=plans['overdue']['count'])
        return dict(data=data, revision=rev, earliest=earliest, date=at,
                    bed_summary=allocations, stats=stats, medical_metrics=projection)
    @staticmethod
    def activity_status(activity, at):
        if activity['status']=='取消': return '已取消'
        if activity['returned'] and at>=activity['returned']: return '已返回'
        if at<activity['start']: return '待开始'
        return '到期未确认' if at>activity['end'] else '进行中'
    def bed_summary(self, state, *, enabled_only=False):
        details=Counter((row['ward'],row['department']) for row in state['beds'].values())
        quantities=Counter()
        for row in state['allocations'].values():
            quantities[row['ward'],row['department']]+=row['count']
        department_ids=[dept['id'] for dept in state['departments'].values()]+[MOBILE]
        out=[]
        for ward in state['wards'].values():
            if enabled_only and ward.get('status') != '启用':
                continue
            mode=ward.get('count_mode','床位明细')
            for department in department_ids:
                key=(ward['id'],department)
                detail,quantity=details[key],quantities[key]
                if detail or quantity:
                    count=quantity if mode=='数量台账' else detail
                    out.append(dict(ward=ward['id'],department=department,count=count,detail=detail,quantity=quantity,mode=mode))
        return out
    def undo_batch(self, batch, revision):
        c=self.connect()
        try:
            c.execute('BEGIN IMMEDIATE')
            if self.revision(c)!=revision: raise Conflict('数据已变化，请刷新后重试')
            rows=c.execute('SELECT * FROM versions WHERE batch=?',(batch,)).fetchall()
            if not rows: raise ValidationError('批次不存在或已撤销')
            if c.execute('SELECT 1 FROM versions WHERE seq>? LIMIT 1',(max(r['seq'] for r in rows),)).fetchone():
                raise ValidationError('此批次之后已有维护记录，请使用历史版本纠错，避免覆盖后续工作')
            c.execute('DELETE FROM versions WHERE batch=?',(batch,))
            schema_version = self.schema_version(c)
            for boundary in c.execute('SELECT DISTINCT effective FROM versions').fetchall():
                self.validate_state(self.snapshot(c,boundary[0]), boundary[0], schema_version)
            c.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',(self.timestamp(),'撤销批次',json.dumps([dict(r) for r in rows],ensure_ascii=False)))
            c.commit()
        except Exception:
            c.rollback();raise
        finally:c.close()
        return {'ok':True}
    def history(self, entity=None, record_id=None):
        with self.connect() as c:
            c.execute('BEGIN')
            if entity and record_id:
                rows=c.execute('SELECT * FROM versions WHERE entity=? AND id=? ORDER BY effective DESC,seq DESC',(entity,record_id))
            else: rows=c.execute('SELECT * FROM versions ORDER BY seq DESC LIMIT 100')
            history = [dict(row, payload=json.loads(row['payload'])) for row in rows]
            if self.schema_version(c) == '5':
                buildings_by_date = {}
                for row in history:
                    if row['entity'] != 'wards':
                        continue
                    effective = row['effective']
                    if effective not in buildings_by_date:
                        buildings_by_date[effective] = self.snapshot(c, effective)['buildings']
                    row['payload'] = self._display_ward(row['payload'], buildings_by_date[effective])
            return history
    def backup(self, folder, name=None):
        folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
        target=folder/(name or ('manual-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3'))
        with self.connect() as source, sqlite3.connect(target, factory=ClosingConnection) as dest:
            source.backup(dest)
        return target
    def daily_backup(self, folder):
        folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
        name='daily-'+date.today().isoformat()+'.sqlite3'
        if not (folder/name).exists(): self.backup(folder,name)
        for old in sorted(folder.glob('daily-*.sqlite3'))[:-30]: old.unlink()
