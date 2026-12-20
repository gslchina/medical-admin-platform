"""Verified daily snapshots and optional independent, portable external copies."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from uuid import uuid4

from .db import ClosingConnection, ValidationError, iso

CHUNK = 64 * 1024
DAILY = re.compile(r'daily-(\d{4}-\d\d-\d\d)\.sqlite3')
COPY_ERRORS = (ValidationError, sqlite3.DatabaseError, OSError)


def daily_name(name):
    m = DAILY.fullmatch(name) if isinstance(name, str) else None
    if not m or iso(m[1])!=m[1]:
        raise ValidationError('日备份名称无效')
    return name


def digest_file(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').digest()


def write_private(path, value):
    """Persist workstation settings separately from every business database."""
    tmp = path.parent/('.'+uuid4().hex+'.part')
    fd = os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as handle:
            json.dump(value,handle,ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class DailyArchive:
    """Only a previously verified, managed daily copy can become a block manifest."""

    def __init__(self, store, folder):
        self.store = store
        self.folder = Path(folder)
        self.path = self.folder/'snapshot-pool-v1.sqlite'

    def connect(self, *, writing=False):
        if self.path.is_symlink():
            raise ValidationError('日备份池不能使用符号链接')
        uri = self.path.resolve().as_uri()+('?mode=rwc' if writing else '?mode=ro')
        conn = sqlite3.connect(uri,uri=True,factory=ClosingConnection)
        conn.execute('PRAGMA trusted_schema=OFF')
        if writing:
            conn.execute('PRAGMA synchronous=FULL')
            conn.execute('BEGIN IMMEDIATE')
            conn.execute('CREATE TABLE IF NOT EXISTS current_copy(id INTEGER PRIMARY KEY CHECK(id=1),name TEXT,hash BLOB)')
            conn.execute('CREATE TABLE IF NOT EXISTS chunks(hash BLOB PRIMARY KEY,content BLOB NOT NULL) WITHOUT ROWID')
            conn.execute('''CREATE TABLE IF NOT EXISTS daily(
                name TEXT PRIMARY KEY,size INTEGER NOT NULL,hash BLOB NOT NULL,blocks BLOB NOT NULL)''')
        return conn

    @staticmethod
    def _read(conn, name, sink=None):
        row = conn.execute('SELECT size,hash,blocks FROM daily WHERE name=?',(daily_name(name),)).fetchone()
        if not row:
            raise ValidationError('找不到对应的日备份')
        size,expected,blocks = row
        if (type(size) is not int or size<=0 or not isinstance(blocks,bytes)
                or len(blocks)!=32*((size+CHUNK-1)//CHUNK) or not isinstance(expected,bytes)):
            raise ValidationError('日备份清单不完整')
        actual = hashlib.sha256()
        total = 0
        for pos in range(0,len(blocks),32):
            key = blocks[pos:pos+32]
            part = conn.execute('SELECT content FROM chunks WHERE hash=?',(key,)).fetchone()
            if (not part or not isinstance(part[0],bytes) or len(part[0])!=min(CHUNK,size-total)
                    or hashlib.sha256(part[0]).digest()!=key):
                raise ValidationError('日备份块缺失或损坏')
            actual.update(part[0])
            total += len(part[0])
            if sink is not None:
                sink.write(part[0])
        if total!=size or actual.digest()!=expected:
            raise ValidationError('日备份摘要不符')
        return expected

    @staticmethod
    def _pack(conn, path, expected):
        keys = bytearray()
        file_hash = hashlib.sha256()
        size = 0
        with path.open('rb') as source:
            while part := source.read(CHUNK):
                key = hashlib.sha256(part).digest()
                keys.extend(key)
                size += len(part)
                file_hash.update(part)
                conn.execute('INSERT OR IGNORE INTO chunks VALUES(?,?)',(key,part))
        if file_hash.digest()!=expected:
            raise ValidationError('待归档日备份已改变，保留原文件')
        prior = conn.execute('SELECT hash FROM daily WHERE name=?',(path.name,)).fetchone()
        if prior and prior[0]!=expected:
            raise ValidationError('该日已有另一份历史备份，保留两个版本')
        conn.execute('INSERT OR IGNORE INTO daily VALUES(?,?,?,?)',(path.name,size,expected,bytes(keys)))
        if DailyArchive._read(conn,path.name)!=expected:
            raise ValidationError('日备份归档未通过复核')

    def advance(self, latest):
        """Commit first. An interrupted handoff can leave two complete copies, never none."""
        daily_name(latest.name)
        if latest.is_symlink() or latest.parent!=self.folder or not self.store.valid_backup(latest):
            raise ValidationError('请检查日备份位置和完整性')
        previous = None
        with self.connect(writing=True) as conn:
            current = conn.execute('SELECT name,hash FROM current_copy WHERE id=1').fetchone()
            if current and daily_name(current[0])<latest.name:
                old = self.folder/current[0]
                if old.is_file() and not old.is_symlink() and self.store.valid_backup(old):
                    self._pack(conn,old,current[1])
                    previous = (old,current[1])
            if current and current[0]>latest.name:
                return
            conn.execute('INSERT OR REPLACE INTO current_copy VALUES(1,?,?)',(latest.name,digest_file(latest)))
        if previous:
            old,expected = previous
            with self.connect() as committed:
                if self._read(committed,old.name)!=expected:
                    raise ValidationError('复读日备份失败，保留原文件')
            if not old.is_symlink() and digest_file(old)==expected:
                old.unlink()
                self.store._checked_backups.pop(old,None)

    @contextmanager
    def materialize(self,name):
        if not self.path.is_file():
            raise ValidationError('找不到完整备份')
        with tempfile.TemporaryDirectory(dir=self.folder,prefix='.export-') as folder:
            out = Path(folder)/daily_name(name)
            with self.connect() as conn, out.open('xb') as sink:
                self._read(conn,name,sink)
            self.store.check_backup(out)
            yield out

    def names(self):
        if not self.path.is_file():
            return []
        with self.connect() as conn:
            return [daily_name(name) for name, in conn.execute('SELECT name FROM daily ORDER BY name DESC')]

    def listing(self):
        result = []
        if not self.path.is_file():
            return result
        with self.connect() as conn:
            for name,size in conn.execute('SELECT name,size FROM daily ORDER BY name DESC'):
                valid = True
                try:
                    self._read(conn,name)
                except ValidationError:
                    valid = False
                result.append(dict(name=daily_name(name),size=size,valid=valid,packed=True))
        return result

    def prune(self):
        files = {p.name:p for p in self.folder.glob('daily-????-??-??.sqlite3') if not p.is_symlink()}
        if len(self.names())+len(files)<=30:
            return
        packed = {r['name'] for r in self.listing() if r['valid']}
        valid = {name for name,path in files.items() if self.store.valid_backup(path)}
        expired = set(sorted(valid|packed,reverse=True)[30:])
        if expired & packed:
            with self.connect(writing=True) as conn:
                conn.executemany('DELETE FROM daily WHERE name=?',[(n,) for n in expired & packed])
                conn.execute('CREATE TEMP TABLE retained(hash BLOB PRIMARY KEY) WITHOUT ROWID')
                for blocks, in conn.execute('SELECT blocks FROM daily'):
                    conn.executemany('INSERT OR IGNORE INTO retained VALUES(?)',
                                     ((blocks[i:i+32],) for i in range(0,len(blocks),32)))
                conn.execute('DELETE FROM chunks WHERE hash NOT IN (SELECT hash FROM retained)')
        for name in expired & valid:
            files[name].unlink()
            self.store._checked_backups.pop(files[name],None)


class BackupManager:
    """Local settings never travel in a business backup. External writes require prior opt-in."""

    def __init__(self,store,folder):
        self.store = store
        self.folder = Path(folder)
        self.pool = DailyArchive(store,folder)
        self.config = store.path.parent/'backup.local.json'
        self.local_problem = ''
        self.pool_problem = ''
        self.external_problem = ''

    def _config(self):
        if self.config.is_symlink():
            raise ValidationError('备份设置不能指向符号链接')
        if not self.config.exists():
            return {}
        try:
            value = json.loads(self.config.read_text(encoding='utf-8'))
        except (OSError,ValueError) as error:
            raise ValidationError('备份设置读取失败，未改动原设置') from error
        if (not isinstance(value,dict) or any(not isinstance(v,str) for v in value.values())
                or (value.get('directory') and not re.fullmatch(r'MedicalAdmin-[a-f0-9]{32}\.sqlite3',value.get('copy','')))):
            raise ValidationError('请核对本机备份设置')
        return value

    def _external(self,directory):
        if not isinstance(directory,str) or not directory.strip() or '\x00' in directory:
            raise ValidationError('请填写已有外部目录的完整路径')
        path = Path(directory.strip())
        if not path.is_absolute() or path.is_symlink():
            raise ValidationError('请使用已挂载的绝对目录，不可选择符号链接')
        if not path.is_dir():
            raise ValidationError('外部目录不可用，请检查设备或挂载位置')
        actual = path.resolve(strict=True)
        if actual.is_relative_to(self.store.path.parent.resolve()) or actual.is_relative_to(self.folder.resolve()):
            raise ValidationError('外部目录不能位于业务库或本机备份目录内')
        return actual

    def _mirror(self,source,settings):
        destination = self._external(settings['directory'])
        final = destination/settings['copy']
        if final.is_symlink() or final.is_dir():
            raise ValidationError('外部副本目标不可写')
        part = destination/('.medical-admin-'+uuid4().hex+'.part')
        if shutil.disk_usage(destination).free<source.stat().st_size:
            raise ValidationError('外部备份目录空间不足')
        try:
            fd = os.open(part,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'wb') as target, source.open('rb') as src:
                shutil.copyfileobj(src,target,1024*1024)
                target.flush()
                os.fsync(target.fileno())
            self.store.check_backup(part)
            if digest_file(part)!=digest_file(source):
                raise ValidationError('外部副本摘要不符，已保留上一份')
            part.replace(final)
        finally:
            part.unlink(missing_ok=True)
        settings['external_at'] = self.store.timestamp()
        settings.pop('external_failed','')
        self.external_problem = ''

    def publish(self,source):
        try:
            settings = self._config()
            settings.update(local_at=self.store.timestamp(),local_file=source.name)
            self.local_problem = ''
            if settings.get('directory'):
                try:
                    self._mirror(source,settings)
                except COPY_ERRORS:
                    settings['external_failed'] = self.store.timestamp()
                    self.external_problem = '外部副本未更新，请检查设备、权限与可用空间。'
            write_private(self.config,settings)
        except COPY_ERRORS:
            self.local_problem = '本机备份已生成，记录时间或外部备份设置时出现问题。'

    def configure(self,body):
        if not isinstance(body,dict) or set(body)!={'directory'} or not isinstance(body['directory'],str):
            raise ValidationError('请核对外部备份设置')
        directory = body['directory']
        settings = self._config()
        if not directory:
            for key in ('directory','copy','external_at','external_failed'):
                settings.pop(key,None)
            write_private(self.config,settings)
            self.external_problem = ''
            return self.status()
        path = str(self._external(directory))
        if settings.get('directory')!=path:
            settings.update(directory=path,copy='MedicalAdmin-'+uuid4().hex+'.sqlite3')
        # A deliberate configuration/test always uses a fresh verified snapshot.
        with tempfile.TemporaryDirectory(dir=self.folder,prefix='.verify-') as tmp:
            source = self.store.backup(Path(tmp))
            try:
                self._mirror(source,settings)
            except OSError as error:
                raise ValidationError('外部副本创建失败，请检查可写权限和剩余空间') from error
        write_private(self.config,settings)
        return self.status()

    def ensure_daily(self):
        try:
            source = self.store.daily_backup(self.folder)
        except COPY_ERRORS:
            self.local_problem = '每日完整备份失败。请先检查空间、权限和本机资料完整性。'
            raise
        self.pool_problem = getattr(self.store,'archive_problem','')
        if source:
            self.publish(source)
        else:
            try:
                if not self._config().get('local_at'):
                    # A legacy installation may already have a validated standalone copy for today.
                    from .db import date
                    daily = self.folder/f'daily-{date.today()}.sqlite3'
                    if daily.is_file() and self.store.valid_backup(daily):
                        self.publish(daily)
            except COPY_ERRORS:
                self.local_problem = '本机备份设置不可读，请检查本机权限。'

    def status(self):
        try:
            settings = self._config()
        except COPY_ERRORS:
            settings = {}
            self.local_problem = '本机备份设置不可读，请检查本机权限。'
        warnings = [s for s in (self.local_problem,self.pool_problem,self.external_problem) if s]
        def stale(stamp):
            try:
                saved = datetime.fromisoformat(stamp)
                return not saved.tzinfo or self.store.local_now()-saved>timedelta(days=3)
            except (ValueError,TypeError):
                return True
        if stale(settings.get('local_at')):
            warnings.append('本机尚无成功备份记录或距上次成功已超过 3 天。')
        if settings.get('directory'):
            if settings.get('external_failed') and not self.external_problem:
                warnings.append('最近一次外部副本更新失败。')
            if stale(settings.get('external_at')):
                warnings.append('外部副本已超过 3 天未成功更新。')
        return dict(directory=settings.get('directory',''),copy=settings.get('copy',''),
                    local_at=settings.get('local_at',''),external_at=settings.get('external_at',''),
                    warnings=warnings)

    def listing(self):
        standalone = []
        for path in self.folder.glob('*.sqlite3'):
            if not path.is_symlink() and path.is_file():
                standalone.append(dict(name=path.name,size=path.stat().st_size,valid=self.store.valid_backup(path)))
        try:
            packed = self.pool.listing()
        except COPY_ERRORS:
            self.pool_problem = '历史备份池暂不可读，请保留原文件并检查存储设备。'
            packed = []
        return sorted(standalone+packed,key=lambda row:row['name'],reverse=True)

    @contextmanager
    def download(self,name,*,packed=False):
        if (not name or Path(name).name!=name or not name.endswith('.sqlite3')
                or '/' in name or '\\' in name or ':' in name or '\x00' in name):
            raise ValidationError('备份名称无效')
        path = self.folder/name
        if packed or not path.exists():
            with self.pool.materialize(name) as source:
                yield source
        elif path.is_symlink() or not path.is_file() or not self.store.valid_backup(path):
            raise ValidationError('备份未通过校验，请重新备份')
        else:
            yield path
