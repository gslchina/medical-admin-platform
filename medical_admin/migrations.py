"""Explicit, backed-up migrations for independent database versions."""
from datetime import datetime
from hashlib import sha256
import hmac
import json
from pathlib import Path
import re
import sqlite3
from typing import Callable, NamedTuple
from uuid import uuid4

from .db import ClosingConnection, Conflict, ValidationError


OFFICE_VERSION = 1
OFFICE_KEY = 'office_schema_version'
OFFICE_WORKFLOW_VERSION = 1
OFFICE_WORKFLOW_KEY = 'office_workflow_schema_version'
OFFICE_WORKFLOW_DATES_SQL = '''CREATE TABLE office_work_item_dates(
    item TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
)'''
LOG_SQL = '''CREATE TABLE IF NOT EXISTS migration_log(
    seq INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    version INTEGER NOT NULL,
    created TEXT NOT NULL,
    detail TEXT NOT NULL,
    UNIQUE(kind, version)
)'''


def table_exists(connection, table):
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def office_version(connection):
    entry = connection.execute('SELECT value FROM meta WHERE key=?', (OFFICE_KEY,)).fetchone()
    if entry is None:
        return None
    if entry[0] != str(OFFICE_VERSION):
        raise ValidationError('办公数据版本不支持，请使用可以识别此版本的程序')
    return OFFICE_VERSION


def office_workflow_version(connection):
    entry = connection.execute('SELECT value FROM meta WHERE key=?', (OFFICE_WORKFLOW_KEY,)).fetchone()
    if entry is None:
        return None
    if entry[0] != str(OFFICE_WORKFLOW_VERSION):
        raise ValidationError('工作事项目录版本不支持，请使用可以识别此版本的程序')
    return OFFICE_WORKFLOW_VERSION


TRAINING_KEY = 'training_schema_version'
TRAINING_VERSION = 1


def training_version(connection):
    entry = connection.execute('SELECT value FROM meta WHERE key=?', (TRAINING_KEY,)).fetchone()
    if entry is not None and entry[0] != str(TRAINING_VERSION):
        raise ValidationError('培训数据版本不支持，请使用可以识别此版本的程序')
    for name in ('training_tasks', 'training_files'):
        if table_exists(connection, name):
            # Restoring a pre-training backup can leave empty, application-owned tables.
            if entry is None and connection.execute(f'SELECT 1 FROM {name} LIMIT 1').fetchone():
                raise ValidationError('培训数据缺少版本标记')
        elif entry is not None:
            raise ValidationError('培训数据表不完整')
    return TRAINING_VERSION if entry else None


def create_training_tables(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS training_tasks(
        id TEXT PRIMARY KEY, payload TEXT NOT NULL)''')
    connection.execute('''CREATE TABLE IF NOT EXISTS training_files(
        id TEXT PRIMARY KEY, item TEXT NOT NULL, department TEXT NOT NULL,
        name TEXT NOT NULL, note TEXT NOT NULL, reported TEXT NOT NULL,
        uploaded TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
        sha256 TEXT NOT NULL, session TEXT NOT NULL, slot TEXT NOT NULL, content BLOB NOT NULL)''')


def start_training(store, revision, save_first, *, folder=None):
    """Only the first explicit save initializes storage. Roll it back with that save on error."""
    def prepare(connection, _when):
        if store.revision(connection) != revision or training_version(connection) is not None:
            raise Conflict('资料已变化，请刷新培训台账后重试')
        return {'tasks': 0, 'files': 0}

    def write(connection, summary, when, backup):
        store.check_backup(backup)
        create_training_tables(connection)
        connection.execute('INSERT INTO meta VALUES(?,?)', (TRAINING_KEY, str(TRAINING_VERSION)))
        log_migration(connection, 'training', TRAINING_VERSION, when, summary)
        return dict(save_first(connection), before_migration=backup.name)

    return run_migration(store, 'training', prepare, write, folder=folder)


def restore_training(source, destination):
    version = training_version(source)
    destination.execute('DELETE FROM meta WHERE key=?', (TRAINING_KEY,))
    for table in ('training_files', 'training_tasks'):
        if table_exists(destination, table):
            destination.execute(f'DELETE FROM {table}')
    if version is None:
        return
    create_training_tables(destination)
    destination.execute('INSERT INTO meta VALUES(?,?)', (TRAINING_KEY, str(version)))
    destination.executemany('INSERT INTO training_tasks VALUES(?,?)',
                            source.execute('SELECT id,payload FROM training_tasks ORDER BY rowid'))
    from .attachments import TRAINING_FIELDS
    destination.executemany('INSERT INTO training_files VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            source.execute('SELECT ' + TRAINING_FIELDS + ',content FROM training_files ORDER BY rowid'))


CONSULTATION_KEY = 'consultation_schema_version'
CONSULTATION_VERSION = 1
CONSULTATION_TABLES = {
    'consultation_events': ('id TEXT PRIMARY KEY, payload TEXT NOT NULL'),
    'consultation_key': ('version INTEGER PRIMARY KEY, wrapped BLOB NOT NULL'),
    'consultation_files': ('id TEXT PRIMARY KEY, item TEXT NOT NULL, partner TEXT NOT NULL, slot TEXT NOT NULL, '
                           'uploaded TEXT NOT NULL, extension TEXT NOT NULL, size INTEGER NOT NULL, '
                           'digest TEXT NOT NULL, content BLOB NOT NULL'),
    'consultation_access': ('id TEXT PRIMARY KEY, file TEXT NOT NULL, accessed TEXT NOT NULL, action TEXT NOT NULL'),
}


def consultation_version(connection):
    entry = connection.execute('SELECT value FROM meta WHERE key=?', (CONSULTATION_KEY,)).fetchone()
    if entry is not None and entry[0] != str(CONSULTATION_VERSION):
        raise ValidationError('会诊数据版本不支持')
    for table in CONSULTATION_TABLES:
        if table_exists(connection, table):
            if entry is None and connection.execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone():
                raise ValidationError('会诊资料缺少版本标记')
        elif entry is not None:
            raise ValidationError('会诊资料表不完整')
    return CONSULTATION_VERSION if entry else None


def create_consultations(connection):
    for table, fields in CONSULTATION_TABLES.items():
        connection.execute(f'CREATE TABLE IF NOT EXISTS {table}({fields})')
    connection.execute('INSERT INTO meta VALUES(?,?)', (CONSULTATION_KEY, str(CONSULTATION_VERSION)))


def start_consultations(store, revision, save_first, *, folder=None):
    def prepare(connection, _when):
        if store.revision(connection) != revision or consultation_version(connection) is not None:
            raise Conflict('会诊台账已变化，请刷新后重试')
        return {'events': 0, 'files': 0}

    def write(connection, summary, when, backup):
        store.check_backup(backup)
        create_consultations(connection)
        log_migration(connection, 'consultations', CONSULTATION_VERSION, when, summary)
        return dict(save_first(connection), before_migration=backup.name)

    return run_migration(store, 'consultations', prepare, write, folder=folder)


def restore_consultations(source, destination):
    version = consultation_version(source)
    destination.execute('DELETE FROM meta WHERE key=?', (CONSULTATION_KEY,))
    for table in CONSULTATION_TABLES:
        if table_exists(destination, table):
            destination.execute(f'DELETE FROM {table}')
    if version is None:
        return
    create_consultations(destination)
    for table, fields in CONSULTATION_TABLES.items():
        # Project only columns of our own schema. Stream encrypted files one at a time.
        columns = [field.split()[0] for field in fields.split(',')]
        names = ','.join(columns)
        params = ','.join('?' for _ in columns)
        destination.executemany(f'INSERT INTO {table}({names}) VALUES({params})',
                                source.execute(f'SELECT {names} FROM {table} ORDER BY rowid'))


def database_identity(connection):
    schema = connection.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0]
    revision = connection.execute(
        "SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name='audit'),0)"
    ).fetchone()[0]
    return schema, office_version(connection), revision, office_workflow_version(connection)


def verify_backup(path, identity):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True,
                         factory=ClosingConnection) as backup:
        if [row[0] for row in backup.execute('PRAGMA integrity_check')] != ['ok']:
            raise ValidationError('迁移前的备份未通过完整性检查')
        if database_identity(backup) != identity:
            raise ValidationError('迁移前的备份版本或修订号不一致')


def write_backup(connection, folder, name, when):
    folder.mkdir(parents=True, exist_ok=True)
    identity = database_identity(connection)
    backup = folder / f'before-{name}-{when:%Y%m%d-%H%M%S-%f}-{uuid4().hex[:12]}.sqlite3'
    with backup.open('xb'):
        pass
    try:
        with sqlite3.connect(backup, factory=ClosingConnection) as destination:
            connection.backup(destination)
        verify_backup(backup, identity)
    except BaseException:
        try:
            backup.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return backup


def run_migration(store, name, prepare, write, *, folder=None):
    """Re-plan under the write lock against the same revision as the full backup."""
    when = store.local_now()
    folder = Path(folder) if folder is not None else store.path.parent / 'backups'
    with store.connect() as connection:
        connection.execute('BEGIN')
        generation = connection.execute('PRAGMA data_version').fetchone()[0]
        plan = prepare(connection, when)
        if plan is None:
            return None
        backup = write_backup(connection, folder, name, when)
        connection.rollback()
        connection.execute('BEGIN IMMEDIATE')
        if (connection.execute('PRAGMA data_version').fetchone()[0] != generation
                or prepare(connection, when) != plan):
            raise Conflict('资料已变化，迁移已取消，请重新预览')
        return write(connection, plan, when, backup)


def log_migration(connection, kind, version, when, summary):
    connection.execute(LOG_SQL)
    connection.execute('INSERT INTO migration_log(kind,version,created,detail) VALUES(?,?,?,?)',
                       (kind, version, when.isoformat(timespec='seconds'),
                        json.dumps(summary, ensure_ascii=False, sort_keys=True)))


def mark_office_version(connection, when, summary):
    if office_version(connection) is not None:
        return False
    connection.execute('INSERT INTO meta VALUES(?,?)', (OFFICE_KEY, str(OFFICE_VERSION)))
    log_migration(connection, 'office-schema', OFFICE_VERSION, when, summary)
    return True


def office_legacy_summary(office, connection, departments):
    """Check old row identities, references and attachment digests without writing."""
    from .attachments import Attachments, FIELDS

    normalized = [office.normalize(row, departments) for row in office.rows(connection)]
    office.validate(normalized)
    items = {row['id']: row for row in normalized}
    if table_exists(connection, 'office_items'):
        if set(items) != {row[0] for row in connection.execute('SELECT id FROM office_items')}:
            raise ValidationError('办公数据编号与存储记录不一致')
    files = Attachments(office.store)
    file_count = 0
    if files.exists(connection):
        for entry in connection.execute('SELECT ' + FIELDS + ',content FROM office_files'):
            metadata = dict(entry)
            content = metadata.pop('content')
            files.validate(metadata, content, items, restoring=True)
            file_count += 1
    return dict(checked=len(items), files=file_count)


def migrate_office(store, revision, *, folder=None, preview=False):
    """Validate old office data and opt in to the independent office version."""
    from .office import Office

    office = Office(store)

    def prepare(connection, when):
        version = office_version(connection)
        if store.revision(connection) != revision:
            raise Conflict('数据已变化，请刷新后重试')
        if version is not None:
            return None
        departments = store.snapshot(connection, when.date().isoformat())['departments']
        return office_legacy_summary(office, connection, departments)

    def write(connection, summary, when, backup):
        mark_office_version(connection, when, summary)
        connection.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                           (when.isoformat(timespec='seconds'), '升级办公数据版本',
                            json.dumps(summary, ensure_ascii=False)))
        return dict(version=OFFICE_VERSION, revision=store.revision(connection),
                    before_migration=backup.name)

    if preview:
        with store.connect() as connection:
            connection.execute('BEGIN')
            summary = prepare(connection, store.local_now())
            return dict(version=OFFICE_VERSION, revision=revision, requires_migration=summary is not None,
                        summary=summary)
    result = run_migration(store, 'office-schema', prepare, write, folder=folder)
    if result is not None:
        return result
    return dict(version=OFFICE_VERSION, revision=revision)


def office_workflow_summary(connection, *, restore_store=None):
    """Check stored identities and bytes. Only complete copies need full restore validation."""
    items = {}
    if table_exists(connection, 'office_items'):
        for identifier, payload in connection.execute('SELECT id,payload FROM office_items'):
            try:
                item = json.loads(payload)
            except (TypeError, ValueError) as error:
                raise ValidationError('办公事项载荷无效') from error
            if (not isinstance(identifier, str) or not identifier or identifier in items
                    or not isinstance(item, dict) or item.get('id') != identifier):
                raise ValidationError('办公事项编号与存储记录不一致')
            items[identifier] = item

    fields = 'id,item,department,size,sha256'
    if restore_store is not None:
        from .attachments import Attachments, FIELDS
        from .office import Office
        Office(restore_store).validate_restore_items(connection, items.values())
        files = Attachments(restore_store)
        fields = FIELDS
    file_ids = {}
    if table_exists(connection, 'office_files'):
        for entry in connection.execute('SELECT ' + fields + ',content FROM office_files'):
            file_id, item_id, department = entry[:3]
            size, digest, content = entry[-3:]
            if not isinstance(file_id, str) or not file_id or file_id in file_ids:
                raise ValidationError('办公附件编号与存储记录不一致')
            if not isinstance(item_id, str) or item_id not in items or not isinstance(department, str):
                raise ValidationError('办公附件关联的事项不存在或无效')
            item = items[item_id]
            targets = item.get('targets', [])
            if department and (item.get('kind') != 'collections'
                               or not isinstance(targets, list) or department not in targets):
                raise ValidationError('办公附件的科室不在对应事项名单中')
            if restore_store is not None:
                files.validate(dict(entry), content, items, restoring=True)
            elif (not isinstance(content, bytes) or type(size) is not int or size != len(content)
                  or sha256(content).hexdigest() != digest):
                raise ValidationError('办公附件字节或摘要不一致')
            file_ids[file_id] = item_id
    linked = set()
    for identifier, item in items.items():
        notes = item.get('notes')
        for note in notes if isinstance(notes, list) else ():
            if not isinstance(note, dict) or 'file_ids' not in note:
                continue
            if not isinstance(note['file_ids'], list):
                raise ValidationError('进展附件列表无效')
            for key in note['file_ids']:
                if not isinstance(key, str) or file_ids.get(key) != identifier or key in linked:
                    raise ValidationError('进展附件缺失、重复或不属于本事项')
                linked.add(key)
    return dict(checked=len(items), files=len(file_ids))


def migrate_office_workflow(store, revision, *, folder=None, preview=False):
    """Add versioned storage for new creation times, retaining old rows verbatim."""
    if type(revision) is not int or revision < 0:
        raise ValidationError('修订号无效')

    def prepare(connection, _when):
        office_version(connection)
        version = office_workflow_version(connection)
        if store.revision(connection) != revision:
            raise Conflict('数据已变化，请刷新后重试')
        if table_exists(connection, 'office_work_item_dates') != (version is not None):
            raise ValidationError('工作事项版本与创建时间表不一致')
        if version is not None:
            return None
        return office_workflow_summary(connection)

    def write(connection, summary, when, backup):
        connection.execute(OFFICE_WORKFLOW_DATES_SQL)
        connection.execute('INSERT INTO meta VALUES(?,?)', (OFFICE_WORKFLOW_KEY, str(OFFICE_WORKFLOW_VERSION)))
        log_migration(connection, 'office-workflow', OFFICE_WORKFLOW_VERSION, when, summary)
        connection.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                           (when.isoformat(timespec='seconds'), '升级工作事项数据版本',
                            json.dumps(summary, ensure_ascii=False)))
        return dict(version=OFFICE_WORKFLOW_VERSION, revision=store.revision(connection),
                    before_migration=backup.name)

    if preview:
        with store.connect() as connection:
            connection.execute('BEGIN')
            summary = prepare(connection, None)
            return dict(version=OFFICE_WORKFLOW_VERSION, revision=revision,
                        requires_migration=summary is not None, summary=summary)
    result = run_migration(store, 'office-workflow', prepare, write, folder=folder)
    if result is not None:
        return result
    return dict(version=OFFICE_WORKFLOW_VERSION, revision=revision)


def _office_item_ids(connection):
    if not table_exists(connection, 'office_items'):
        return set()
    return {row[0] for row in connection.execute('SELECT id FROM office_items')}


def _work_item_dates(connection, workflow_version):
    if table_exists(connection, 'office_work_item_dates') != (workflow_version is not None):
        raise ValidationError('备份的工作事项版本与创建时间表不一致')
    if workflow_version is None:
        return []
    known = _office_item_ids(connection)
    entries = []
    seen = set()
    for item, created_at in connection.execute('SELECT item,created_at FROM office_work_item_dates'):
        if not isinstance(item, str) or item not in known or item in seen:
            raise ValidationError('备份的创建时间关联事项无效')
        try:
            created = datetime.fromisoformat(created_at)
        except (TypeError, ValueError) as error:
            raise ValidationError('备份的工作事项创建时间无效') from error
        if created.utcoffset() is None:
            raise ValidationError('备份的工作事项创建时间缺少时区偏移')
        entries.append((item, created_at))
        seen.add(item)
    return entries


def _restore_work_item_dates(destination, workflow_version, entries):
    if not {item for item, _ in entries} <= _office_item_ids(destination):
        raise ValidationError('恢复的创建时间关联事项不存在')
    destination.execute('DELETE FROM meta WHERE key=?', (OFFICE_WORKFLOW_KEY,))
    if table_exists(destination, 'office_work_item_dates'):
        destination.execute('DROP TABLE office_work_item_dates')
    if workflow_version is not None:
        destination.execute('INSERT INTO meta VALUES(?,?)', (OFFICE_WORKFLOW_KEY, str(workflow_version)))
        destination.execute(OFFICE_WORKFLOW_DATES_SQL)
        destination.executemany('INSERT INTO office_work_item_dates VALUES(?,?)', entries)


class BusinessModule(NamedTuple):
    """A versioned extension of the core medical and office tables."""
    kind: str
    label: str
    version: Callable
    restore: Callable
    service: type
    undo_options: dict | None

    def validate(self, store, connection, *, undo=False):
        # Undo only needs to recheck live references to the dated medical data.
        if undo and self.undo_options is None:
            return
        options = self.undo_options if undo else {}
        self.service(store).validate_stored(connection, **options)


def business_modules():
    """Resolve locally to keep the migration helpers usable by each service."""
    from .office import Training, Consultations
    from .quality import Quality, quality_version, restore_quality
    from .technology import Technology, technology_version, restore_technology

    return (
        BusinessModule('training', '培训', training_version, restore_training, Training, {'files': False}),
        BusinessModule('consultations', '会诊', consultation_version, restore_consultations, Consultations, None),
        BusinessModule('technology', '医疗技术与授权', technology_version, restore_technology, Technology, {}),
        BusinessModule('quality', '病历质控', quality_version, restore_quality, Quality, {}),
    )


def read_migration_metadata(source):
    """Check markers and logs before either publishing or restoring a copy."""
    schema, version, _, workflow_version = database_identity(source)
    dates = _work_item_dates(source, workflow_version)
    expected = set()
    for module in business_modules():
        enabled = module.version(source)
        if enabled is not None:
            expected.add((module.kind, enabled))
    if version is not None:
        expected.add(('office-schema', OFFICE_VERSION))
    if schema == '5':
        expected.add(('building-id', 5))
    if workflow_version is not None:
        expected.add(('office-workflow', OFFICE_WORKFLOW_VERSION))
    records = []
    if table_exists(source, 'migration_log'):
        records = source.execute('SELECT seq,kind,version,created,detail FROM migration_log ORDER BY seq').fetchall()
    if {(row['kind'], row['version']) for row in records} != expected or len(records) != len(expected):
        raise ValidationError('备份的数据版本与迁移记录不一致')
    for row in records:
        try:
            created = datetime.fromisoformat(row['created'])
            summary = json.loads(row['detail'])
        except (TypeError, ValueError) as error:
            raise ValidationError('备份的迁移记录格式无效') from error
        if (created.utcoffset() is None or not isinstance(summary, dict)
                or any(type(count) is not int or count < 0 for count in summary.values())):
            raise ValidationError('备份的迁移记录格式无效')
    return version, workflow_version, dates, records


def restore_migration_metadata(source, destination):
    """Copy recognized marker and log rows to tables owned by this application."""
    version, workflow_version, dates, records = read_migration_metadata(source)
    _restore_work_item_dates(destination, workflow_version, dates)
    for module in business_modules():
        module.restore(source, destination)
    destination.execute('DELETE FROM meta WHERE key=?', (OFFICE_KEY,))
    if version is not None:
        destination.execute('INSERT INTO meta VALUES(?,?)', (OFFICE_KEY, str(version)))
    if not records:
        if table_exists(destination, 'migration_log'):
            destination.execute('DROP TABLE migration_log')
        return

    destination.execute(LOG_SQL)
    destination.execute('DELETE FROM migration_log')
    destination.executemany('INSERT INTO migration_log VALUES(?,?,?,?,?)', records)


def read_sequences(source):
    positions = {}
    for table in ('versions', 'audit'):
        records = source.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (table,)).fetchall()
        maximum = source.execute(f'SELECT COALESCE(MAX(seq),0) FROM {table}').fetchone()[0]
        high_water = records[0][0] if records else 0
        if len(records) > 1 or type(high_water) is not int or type(maximum) is not int or high_water < maximum:
            raise ValidationError('备份的历史序号无效')
        positions[table] = high_water if records else None
    return positions


def restore_sequences(source, destination):
    """Restore the counters that determine medical history and the revision."""
    for table, high_water in read_sequences(source).items():
        destination.execute('DELETE FROM sqlite_sequence WHERE name=?', (table,))
        if high_water is not None:
            destination.execute('INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)', (table, high_water))


def _building_map(mappings):
    if not isinstance(mappings, list):
        raise ValidationError('楼幢映射须为列表')
    entries = {}
    for item in mappings:
        if not isinstance(item, dict):
            raise ValidationError('楼幢映射行格式无效')
        seq = item.get('seq')
        fields = ('ward_id', 'effective', 'source_name', 'building_id')
        if (type(seq) is not int or seq <= 0 or seq in entries
                or any(not isinstance(item.get(key), str) for key in fields)
                or any(not item[key] for key in ('ward_id', 'effective', 'building_id'))):
            raise ValidationError('楼幢映射的病区版本、原名或目标编号无效或重复')
        entries[seq] = dict(seq=seq, **{key: item[key] for key in fields})
    return entries


def _building_confirmation(store, connection, schema, revision, entries):
    digest = hmac.new(store._building_migration_key, digestmod=sha256)

    def add(value):
        digest.update(json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8'))
        digest.update(b'\n')

    add([schema, revision])
    for entry in sorted(entries.values(), key=lambda row: row['seq']):
        add(entry)
    for row in connection.execute('SELECT * FROM versions ORDER BY seq'):
        add(tuple(row))
    return digest.hexdigest()


def _building_candidates(buildings, source_name):
    if not source_name:
        return []
    candidates = []
    for building in buildings.values():
        aliases = building.get('aliases') or ''
        names = {building['name'], aliases}
        names.update(value.strip() for value in re.split(r'[、，,；;\r\n]', aliases))
        if source_name in names:
            candidates.append(building['id'])
    return candidates


def _remap_ward(store, row, buildings, first_building_dates, entry):
    payload = json.loads(row['payload'])
    key = dict(ward_id=row['id'], seq=row['seq'], effective=row['effective'],
               source_name=payload.get('building', ''))
    if not isinstance(key['source_name'], str):
        return key, None, dict(key, code='invalid_source')
    if entry is None:
        candidates = _building_candidates(buildings, key['source_name'])
        if not candidates:
            code = 'missing_building'
        elif len(candidates) > 1:
            code = 'ambiguous_building'
        elif buildings[candidates[0]]['status'] != '启用':
            code = 'disabled_building'
        else:
            code = 'missing_mapping'
        return key, None, dict(key, code=code, candidate_ids=candidates)
    if any(entry[field] != value for field, value in key.items()):
        return key, None, dict(key, code='stale_mapping')
    target_id = entry['building_id']
    target = buildings.get(target_id)
    details = dict(key, building_id=target_id)
    if target is None:
        first_date = first_building_dates.get(target_id)
        if first_date is not None and first_date > key['effective']:
            return details, None, dict(details, code='not_effective', building_effective=first_date)
        return details, None, dict(details, code='missing_building')
    if target['status'] != '启用':
        return details, None, dict(details, code='disabled_building')
    if not store.valid_ward_floor(payload.get('floor', ''), target['floors']):
        return details, None, dict(details, code='invalid_floor')
    details['building_name'] = target['name']
    payload['building'] = target_id
    return details, payload, None


def _building_boundary_issues(store, state, at, resolved):
    buildings, wards = state['buildings'], state['wards']
    linked = {}
    for group in ('beds', 'allocations'):
        for row in state[group].values():
            linked.setdefault(row['ward'], []).append(row['id'])

    issues = []
    for ward in wards.values():
        fields = dict(ward_id=ward['id'], seq=ward['seq'], effective=at)
        if ward['status'] == '停用' and ward['id'] in linked:
            issues.append(dict(fields, code='d5', linked_ids=sorted(linked[ward['id']])))
        if ward['id'] not in resolved:
            continue
        building = buildings.get(ward['building'])
        fields['building_id'] = ward['building']
        if not building:
            issues.append(dict(fields, code='missing_building'))
        elif ward['status'] == '启用' and building['status'] != '启用':
            issues.append(dict(fields, code='disabled_building'))
        elif not store.valid_ward_floor(ward['floor'], building['floors']):
            issues.append(dict(fields, code='invalid_floor'))

    groups = {}
    for bed in state['beds'].values():
        ward = wards.get(bed['ward'])
        if ward and ward['id'] in resolved:
            groups.setdefault((ward['building'], bed['number']), []).append(bed)
    for (building_id, number), beds in groups.items():
        if len(beds) > 1:
            issues.append(dict(code='duplicate_bed', effective=at, building_id=building_id,
                               number=number, bed_ids=sorted(bed['id'] for bed in beds),
                               ward_ids=sorted({bed['ward'] for bed in beds})))
    if not issues and len(resolved) == len(wards):
        try:
            store.validate_state(state, at, '5')
        except ValidationError as error:
            issues.append(dict(code='invalid_state', effective=at, reason=str(error)))
    return issues


def _building_plan(store, connection, entries):
    schema = store.schema_version(connection)
    revision = store.revision(connection)
    report = dict(schema=schema, revision=revision, ready=True, rows=[], issues=[], confirmation=None)
    if schema == '5':
        return report, {}
    if schema != '4':
        raise ValidationError('请先使用受支持的方式升级到数据库版本 4')
    report['confirmation'] = _building_confirmation(store, connection, schema, revision, entries)
    first_building_dates = dict(connection.execute(
        "SELECT id,MIN(effective) FROM versions WHERE entity='buildings' GROUP BY id"
    ).fetchall())
    updates = {}
    wards_by_date = {}
    for row in connection.execute("SELECT * FROM versions WHERE entity='wards' ORDER BY effective,seq"):
        wards_by_date.setdefault(row['effective'], []).append(row)
    remaining = entries.copy()

    for boundary, in connection.execute('SELECT DISTINCT effective FROM versions ORDER BY effective'):
        state = store.snapshot(connection, boundary)
        for row in wards_by_date.get(boundary, []):
            entry = remaining.pop(row['seq'], None)
            details, payload, issue = _remap_ward(store, row, state['buildings'], first_building_dates, entry)
            report['rows'].append(details)
            if issue is not None:
                report['issues'].append(issue)
            else:
                updates[row['seq']] = payload
        resolved = set()
        for identifier, ward in state['wards'].items():
            patch = updates.get(ward['seq'])
            if patch is not None:
                ward['building'] = patch['building']
                resolved.add(identifier)
        report['issues'].extend(_building_boundary_issues(store, state, boundary, resolved))

    report['issues'].extend(dict(row, code='stale_mapping') for row in remaining.values())
    report['ready'] = not report['issues']
    return report, updates


def preview_building_migration(store, mappings):
    entries = _building_map(mappings)
    with store.connect() as connection:
        connection.execute('BEGIN')
        return _building_plan(store, connection, entries)[0]


def migrate_buildings(store, mappings, confirmation, *, folder=None):
    entries = _building_map(mappings)

    def prepare(connection, _when):
        report, updates = _building_plan(store, connection, entries)
        if report['schema'] == '5':
            return None
        if (not isinstance(confirmation, str) or not confirmation.isascii()
                or not hmac.compare_digest(report['confirmation'], confirmation)):
            raise Conflict('楼幢映射预览已失效，请重新预览')
        if not report['ready']:
            raise ValidationError('楼幢映射仍有阻断项，请处理后重新预览')
        return updates

    def write(connection, updates, when, backup):
        for seq, payload in updates.items():
            connection.execute('UPDATE versions SET payload=? WHERE seq=?',
                               (json.dumps(payload, ensure_ascii=False), seq))
        connection.execute("UPDATE meta SET value='5' WHERE key='schema'")
        summary = dict(ward_versions=len(updates))
        log_migration(connection, 'building-id', 5, when, summary)
        connection.execute('INSERT INTO audit(created,action,detail) VALUES(?,?,?)',
                           (when.isoformat(timespec='seconds'), '迁移楼幢引用',
                            json.dumps(summary, ensure_ascii=False)))
        return dict(changed=True, schema='5', revision=store.revision(connection), backup=backup.name)

    result = run_migration(store, 'building-id', prepare, write, folder=folder)
    if result is not None:
        return result
    with store.connect() as connection:
        connection.execute('BEGIN')
        return dict(changed=False, schema=store.schema_version(connection), revision=store.revision(connection))
