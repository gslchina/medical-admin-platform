"""Backup policy exercises use only disposable stores and locally generated files."""
import base64
from datetime import date, datetime, timedelta, timezone
import hashlib
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import test_http
from medical_admin.attachments import Attachments
from medical_admin.backup import BackupManager, DailyArchive, digest_file
from medical_admin.db import Store, ValidationError
from medical_admin.office import Office


class MovingDay(date):
    value = date(2026,1,1)

    @classmethod
    def today(cls):
        return cls.value


class Archive(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = datetime(2026,1,1,10,tzinfo=timezone(timedelta(hours=8)))
        self.store = Store(self.root/'local'/'test.sqlite3',
                           clock=lambda:self.now,offset=lambda _:timedelta(hours=8))
        self.folder = self.store.path.parent/'backups'
        self.external = self.root/'device'
        self.external.mkdir()
        self.manager = BackupManager(self.store,self.folder)
        self.pool = self.manager.pool
        clock = patch('medical_admin.db.date',MovingDay)
        clock.start()
        self.addCleanup(clock.stop)
        self.set_day(0)

    def set_day(self,n):
        self.now = datetime(2026,1,1,10,tzinfo=timezone(timedelta(hours=8)))+timedelta(days=n)
        MovingDay.value = self.now.date()
        return self.folder/f'daily-{MovingDay.value}.sqlite3'

    def test_pool_reuses_unchanged_attachment_and_reconstructs_exact_database(self):
        content = base64.b64encode(random.Random(712).randbytes(1024*1024))
        office = Office(self.store)
        response = office.change(dict(action='save',item=dict(title='合成依据',kind='tasks',
                                 status='进行中',priority='中',date='2026-01-01'),revision=office.read()['revision']))
        item = response['items'][0]['id']
        response = office.change(dict(action='upload',id=item,revision=response['revision'],name='合成.txt',
                                      file=base64.b64encode(content).decode()))
        file = response['files'][0]['id']
        digests = {}
        for i in range(8):
            target = self.set_day(i)
            self.store.apply([dict(entity='departments',effective='2026-01-01',
                                   data=dict(name='合成科室'+str(i),category='临床',status='启用'))])
            self.manager.ensure_daily()
            digests[target.name] = digest_file(target)
        self.assertEqual(len(self.pool.names()),7)
        self.assertEqual(len(list(self.folder.glob('daily-*.sqlite3'))),1)
        self.assertLess(self.pool.path.stat().st_size,3*len(content))
        for name, expected in digests.items():
            with self.manager.download(name) as path:
                self.assertEqual(digest_file(path),expected)
                with sqlite3.connect(path) as conn:
                    blob, sha = conn.execute('SELECT content,sha256 FROM office_files WHERE id=?',(file,)).fetchone()
                    self.assertEqual(blob,content)
                    self.assertEqual(sha,hashlib.sha256(content).hexdigest())
                conn.close()
        self.assertFalse(list(self.folder.glob('.export-*')))

    def test_interrupted_pack_preserves_both_days_and_recovers_without_partial_manifest(self):
        one = self.set_day(0)
        self.manager.ensure_daily()
        before = one.read_bytes()
        two = self.set_day(1)
        original = DailyArchive._pack
        def abort(*args):
            original(*args)
            raise sqlite3.OperationalError('simulated interrupted publication')
        with patch.object(DailyArchive,'_pack',side_effect=abort):
            self.manager.ensure_daily()
        self.assertEqual(one.read_bytes(),before)
        self.assertTrue(self.store.valid_backup(two))
        self.assertEqual(self.pool.names(),[])
        self.assertTrue(self.manager.status()['warnings'])
        self.set_day(2)
        self.manager.ensure_daily()
        with self.manager.download(one.name) as restored:
            self.assertEqual(restored.read_bytes(),before)
        self.assertFalse(self.manager.status()['warnings'])

    def test_broken_chunks_cannot_be_exported_and_do_not_replace_last_good_daily(self):
        target = self.set_day(0)
        self.manager.ensure_daily()
        latest = self.set_day(1)
        self.manager.ensure_daily()
        with self.pool.connect(writing=True) as conn:
            conn.execute("UPDATE chunks SET content=x'00'")
        self.assertFalse(self.pool.listing()[0]['valid'])
        with self.assertRaises(ValidationError), self.manager.download(target.name):
            self.fail('must not deliver damaged bytes')
        self.assertTrue(self.store.valid_backup(latest))

    def test_retention_counts_verified_copies_together_and_preserves_manual(self):
        manual = self.store.backup(self.folder)
        for i in range(34):
            self.set_day(i)
            self.manager.ensure_daily()
        days = [item['name'] for item in self.manager.listing() if item['name'].startswith('daily-')]
        self.assertEqual(len(days),30)
        self.assertEqual(min(days),'daily-2026-01-05.sqlite3')
        self.assertTrue(manual.exists())

    def test_explicit_portable_mirror_corruption_missing_device_and_three_day_boundary(self):
        self.manager.ensure_daily()
        self.assertEqual(list(self.external.iterdir()),[])
        for bad in (str(self.store.path.parent),str(self.folder),'../directory',str(self.root/'offline')):
            with self.assertRaises(ValidationError):
                self.manager.configure(dict(directory=bad))
        status = self.manager.configure(dict(directory=str(self.external)))
        target = self.external/status['copy']
        self.assertTrue(self.store.valid_backup(target))
        before = digest_file(target)
        self.set_day(3)
        self.assertFalse(self.manager.status()['warnings'])
        self.now += timedelta(seconds=1)
        self.assertEqual(len(self.manager.status()['warnings']),2)
        with patch('medical_admin.backup.shutil.copyfileobj',side_effect=InterruptedError):
            self.manager.ensure_daily()
        self.assertEqual(digest_file(target),before)
        self.assertEqual(list(self.external.iterdir()),[target])
        self.assertTrue(self.manager.status()['warnings'])
        self.external.rename(self.root/'unmounted')
        self.set_day(4)
        self.manager.ensure_daily()
        self.assertFalse(self.external.exists())
        self.assertTrue(self.manager.status()['warnings'])
        (self.root/'unmounted').rename(self.external)
        with patch('medical_admin.backup.shutil.disk_usage',return_value=type('Disk',(),dict(free=0))()):
            with self.assertRaises(ValidationError):
                self.manager.configure(dict(directory=str(self.external)))
        self.assertEqual(digest_file(target),before)
        self.assertFalse(self.manager.configure(dict(directory=str(self.external)))['warnings'])
        self.manager.configure(dict(directory=''))
        self.assertTrue(target.is_file())
        self.assertEqual(self.manager.status()['directory'],'')

    def test_invalid_names_and_symlinks_never_disclose_another_file(self):
        self.manager.ensure_daily()
        other = self.store.backup(self.external)
        for name in ['../'+other.name,str(other),'daily-2099-12-33.sqlite3','pool.sqlite']:
            with self.assertRaises(ValidationError), self.manager.download(name):
                self.fail('invalid filename accepted')
        link = self.folder/'link.sqlite3'
        try:
            link.symlink_to(other)
        except OSError:
            self.skipTest('symbolic links unavailable')
        with self.assertRaises(ValidationError), self.manager.download(link.name):
            self.fail('symlink accepted')


class ArchiveHTTP(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def test_archived_file_stream_and_upload_round_trip(self):
        initial = next(self.server.backups.glob('daily-*.sqlite3'))
        content = initial.read_bytes()
        with patch('medical_admin.db.date',MovingDay):
            MovingDay.value = date.fromisoformat(initial.name[6:16])+timedelta(days=1)
            self.server.backup_manager.ensure_daily()
        row = next(r for r in self.request('/api/backups') if r['name']==initial.name)
        self.assertTrue(row['packed'] and row['valid'])
        raw = self.request('/api/backup/download?packed=1&name='+initial.name)
        self.assertEqual(raw,content)
        self.assertTrue(self.request('/api/restore',dict(file=base64.b64encode(raw).decode()))['reload'])
        with self.assertRaises(HTTPError) as denied:
            self.request('/api/backup/settings',dict(directory=''),token=False)
        self.assertEqual(denied.exception.code,403)
        denied.exception.close()
