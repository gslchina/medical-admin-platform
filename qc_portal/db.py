"""The QC companion owns one database in its own directory."""
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

VERSION = 1
APP_ID = 0x51435031
FILE = 'qc-portal.sqlite3'


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def connect(path):
    con = sqlite3.connect(path, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA trusted_schema=OFF")
    return con


def initialize(path):
    from . import auth
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600, exist_ok=False)
    con = connect(path)
    try:
        version = con.execute("PRAGMA user_version").fetchone()[0]
        identity = con.execute("PRAGMA application_id").fetchone()[0]
        if identity == APP_ID and version == VERSION:
            return
        if identity or version or con.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone():
            raise ValueError('不是兼容的质控专用库，未修改。')
        con.execute('BEGIN IMMEDIATE')
        auth.init_schema(con)
        schema = f"""
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY, month TEXT NOT NULL, mode TEXT NOT NULL,
            kind TEXT NOT NULL, title TEXT NOT NULL, due TEXT NOT NULL,
            settings TEXT NOT NULL, creator INTEGER NOT NULL REFERENCES users,
            created TEXT NOT NULL, population INTEGER NOT NULL, selected INTEGER NOT NULL
        );
        CREATE UNIQUE INDEX monthly_once ON tasks(month, kind) WHERE mode='monthly';
        CREATE TABLE cases (
            id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks,
            ref TEXT NOT NULL, dept TEXT NOT NULL, event TEXT NOT NULL,
            stage TEXT NOT NULL CHECK(stage IN ('运行','归档')),
            inspector INTEGER REFERENCES users, state TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
            result TEXT NOT NULL DEFAULT '{{}}', channel TEXT NOT NULL DEFAULT '',
            feedback TEXT NOT NULL DEFAULT '', request TEXT NOT NULL DEFAULT '',
            deadline TEXT NOT NULL DEFAULT '', response TEXT NOT NULL DEFAULT '',
            updated TEXT NOT NULL, UNIQUE(task, ref, dept, event)
        );
        CREATE INDEX assigned ON cases(inspector, state);
        CREATE INDEX departments ON cases(dept, state);
        CREATE TABLE history (
            id INTEGER PRIMARY KEY, item INTEGER NOT NULL REFERENCES cases, revision INTEGER NOT NULL,
            actor INTEGER NOT NULL REFERENCES users, at TEXT NOT NULL, action TEXT NOT NULL,
            note TEXT NOT NULL, snapshot TEXT NOT NULL, UNIQUE(item,revision)
        );
        CREATE TABLE presets (
            name TEXT PRIMARY KEY, data TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users,
            updated TEXT NOT NULL
        );
        PRAGMA user_version={VERSION};
        PRAGMA application_id={APP_ID};
        """
        for statement in schema.split(';'):
            if statement.strip():
                con.execute(statement)
        con.commit()
    finally:
        con.close()


def snapshot(source, target):
    """Copy to a new, private standalone file only. No destructive restore."""
    source, target = Path(source), Path(target)
    if not source.is_file() or source.is_symlink() or target.exists():
        raise ValueError('请选择现有质控库和全新的目标路径')
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as origin:
        if (origin.execute('PRAGMA application_id').fetchone()[0] != APP_ID or
                origin.execute('PRAGMA user_version').fetchone()[0] != VERSION):
            raise ValueError('备份来源不是兼容的质控库')
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
            temp=Path(scratch)/FILE
            temp.touch(mode=0o600)
            with closing(connect(temp)) as dest:
                origin.backup(dest)
                if dest.execute('PRAGMA integrity_check').fetchall()[0][0] != 'ok' or dest.execute(
                        'PRAGMA foreign_key_check').fetchone():
                    raise ValueError('备份未通过完整性检查，请勿使用')
            # Publish only a complete snapshot, without overwriting an existing path.
            os.link(temp, target)


def daily(path):
    day=now()[:10]
    folder=Path(path).parent/'qc-snapshots'
    target=folder/(day+'.sqlite3')
    if folder.is_symlink() or target.is_symlink():
        raise ValueError('质控快照目录不能使用符号链接')
    if not target.exists():
        snapshot(path,target)
    else:
        with closing(sqlite3.connect(target.resolve().as_uri()+'?mode=ro',uri=True)) as con:
            if con.execute('PRAGMA application_id').fetchone()[0]!=APP_ID or con.execute(
                    'PRAGMA quick_check').fetchone()[0]!='ok':
                raise ValueError('当日快照核验失败，请检查质控目录')
    return day
