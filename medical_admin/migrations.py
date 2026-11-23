"""Explicit, backed-up migrations for independent database versions."""
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .db import ClosingConnection, Conflict, ValidationError


OFFICE_VERSION = 1
OFFICE_KEY = 'office_schema_version'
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


def database_identity(connection):
    schema = connection.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0]
    revision = connection.execute(
        "SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name='audit'),0)"
    ).fetchone()[0]
    return schema, office_version(connection), revision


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


def restore_migration_metadata(source, destination):
    """Copy recognized marker and log rows to tables owned by this application."""
    schema, version, _ = database_identity(source)
    expected = set()
    if version is not None:
        expected.add(('office-schema', OFFICE_VERSION))
    if schema == '5':
        expected.add(('building-id', 5))
    records = []
    if table_exists(source, 'migration_log'):
        records = source.execute('SELECT seq,kind,version,created,detail FROM migration_log ORDER BY seq').fetchall()
    if {(row['kind'], row['version']) for row in records} != expected or len(records) != len(expected):
        raise ValidationError('备份的数据版本与迁移记录不一致')
    destination.execute('DELETE FROM meta WHERE key=?', (OFFICE_KEY,))
    if version is not None:
        destination.execute('INSERT INTO meta VALUES(?,?)', (OFFICE_KEY, str(version)))
    if not records:
        if table_exists(destination, 'migration_log'):
            destination.execute('DROP TABLE migration_log')
        return

    destination.execute(LOG_SQL)
    destination.execute('DELETE FROM migration_log')
    for row in records:
        try:
            created = datetime.fromisoformat(row['created'])
            summary = json.loads(row['detail'])
        except (TypeError, ValueError) as error:
            raise ValidationError('备份的迁移记录格式无效') from error
        if (created.utcoffset() is None or not isinstance(summary, dict)
                or any(type(count) is not int or count < 0 for count in summary.values())):
            raise ValidationError('备份的迁移记录格式无效')
        destination.execute('INSERT INTO migration_log VALUES(?,?,?,?,?)', tuple(row))


def restore_sequences(source, destination):
    """Restore the counters that determine medical history and the revision."""
    for table in ('versions', 'audit'):
        records = source.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (table,)).fetchall()
        maximum = source.execute(f'SELECT COALESCE(MAX(seq),0) FROM {table}').fetchone()[0]
        high_water = records[0][0] if records else 0
        if len(records) > 1 or type(high_water) is not int or high_water < maximum:
            raise ValidationError('备份的历史序号无效')
        destination.execute('DELETE FROM sqlite_sequence WHERE name=?', (table,))
        if records:
            destination.execute('INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)', (table, high_water))
