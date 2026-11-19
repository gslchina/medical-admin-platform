"""Streaming restore cleanup against synthetic temporary databases only."""
import json
import os
import stat
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from test_web_security import WebSecurity
from medical_admin.server import Server
from medical_admin.db import Store

class RestoreCleanup(unittest.TestCase):
    setUp=WebSecurity.setUp
    stop=WebSecurity.stop
    request=WebSecurity.request

    def restore(self):
        raw=self.store.backup(Path(self.temp.name)/'source').read_bytes()
        code,headers,body=self.request('/api/restore','POST',raw,
            {'Content-Type':'application/octet-stream','X-App-Token':self.server.token})
        self.assertEqual(code,200,body)
        result=json.loads(body)
        self.assertEqual(set(result),{'before_restore','reload'})
        self.assertTrue(result['reload'])
        return result

    def test_response_observes_cleanup_twenty_times(self):
        for index in range(20):
            with self.subTest(iteration=index):
                self.restore()
                self.assertEqual(list(Path(self.temp.name).glob('restore-*.sqlite3')),[])

    def test_permission_error_retries_before_response(self):
        original=Path.unlink;attempts=[]
        def unlink(path,*args,**kwargs):
            if path.name.startswith('restore-'):
                attempts.append(path.name)
                if len(attempts)<3:raise PermissionError('synthetic sharing conflict')
            return original(path,*args,**kwargs)
        with patch.object(Path,'unlink',unlink):self.restore()
        self.assertEqual(len(attempts),3)
        self.assertEqual(list(Path(self.temp.name).glob('restore-*.sqlite3')),[])

    def test_failed_cleanup_returns_success_then_startup_sweeps(self):
        original=Path.unlink;attempts=[]
        def unlink(path,*args,**kwargs):
            if path.name.startswith('restore-'):
                attempts.append(path.name);raise OSError('synthetic sharing conflict')
            return original(path,*args,**kwargs)
        with self.assertLogs('medical_admin.server',level='WARNING') as log:
            with patch.object(Path,'unlink',unlink):self.restore()
        self.assertEqual(len(attempts),5)
        leftovers=list(Path(self.temp.name).glob('restore-*.sqlite3'))
        self.assertEqual(len(leftovers),1)
        self.assertEqual(len(log.records),1)
        self.assertIn(leftovers[0].name,log.output[0]);self.assertNotIn(self.temp.name,log.output[0])
        old=time.time()-120;os.utime(leftovers[0],(old,old))
        # Constructor only: no connection to any real application data or listener.
        with self.assertLogs('medical_admin.server',level='INFO') as swept:
            server=Server(('127.0.0.1',0),self.store);server.server_close()
        self.assertFalse(leftovers[0].exists())
        self.assertTrue(all(self.temp.name not in x and leftovers[0].name not in x for x in swept.output))

    def test_startup_sweep_is_narrow_and_preserves_protected_files(self):
        root=Path(self.temp.name);old=time.time()-120
        stale=root/'restore-stale.sqlite3';stale.write_bytes(b'synthetic')
        fresh=root/'restore-fresh.sqlite3';fresh.write_bytes(b'synthetic')
        others=[root/'restore-near.sqlite3.extra',root/'xrestore-near.sqlite3',root/'other.sqlite3',root/'restore-near.sqlite']
        for p in others:p.write_bytes(b'synthetic')
        nested=root/'backups'/'restore-backup.sqlite3';nested.write_bytes(b'synthetic')
        directory=root/'restore-directory.sqlite3';directory.mkdir()
        link=root/'restore-link.sqlite3';target=root/'link-target';target.write_bytes(b'synthetic')
        real_link=True
        try:link.symlink_to(target)
        except OSError:real_link=False;link.write_bytes(b'synthetic')
        protected=Store(root/'restore-main.sqlite3')
        protected_files=[self.store.path,protected.path,root/'auth.json',*others,nested,target]
        before={p:p.read_bytes() for p in protected_files}
        for p in [stale,*protected_files,directory]:os.utime(p,(old,old))
        if not real_link:os.utime(link,(old,old))
        else:
            try:os.utime(link,(old,old),follow_symlinks=False)
            except (OSError,NotImplementedError):pass
        original=Path.lstat
        def lstat(path,*args,**kwargs):
            info=original(path,*args,**kwargs)
            if path==link:
                # Always exercise the age-qualified link, even on systems that
                # cannot set a link's own timestamp without following it.
                values=list(info);values[0]=stat.S_IFLNK|0o777;values[8]=old
                return os.stat_result(values)
            return info
        with patch.object(Path,'lstat',lstat):
            server=Server(('127.0.0.1',0),protected);server.server_close()
        self.assertFalse(stale.exists());self.assertTrue(fresh.exists());self.assertTrue(directory.is_dir())
        self.assertTrue(link.is_symlink() if real_link else link.exists())
        for p,content in before.items():self.assertEqual(p.read_bytes(),content,str(p))
        print('cleanup symlink coverage:', 'real symlink' if real_link else 'simulated lstat symlink (OS privilege unavailable)')

    @unittest.skipUnless(os.name=='nt','Windows case-insensitive file identity')
    def test_formal_database_case_alias_is_never_swept(self):
        root=Path(self.temp.name)
        actual=Store(root/'restore-MAIN.sqlite3')
        alias=Store(root/'restore-main.sqlite3')
        old=time.time()-120;os.utime(actual.path,(old,old))
        original=actual.path.read_bytes()
        server=Server(('127.0.0.1',0),alias);server.server_close()
        self.assertTrue(actual.path.exists())
        self.assertEqual(actual.path.read_bytes(),original)

if __name__=='__main__':unittest.main()
