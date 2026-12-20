"""Only disposable files. Exercise startup cleanup on the actual test volume."""
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

from medical_admin.server import sweep_stale_restores


class RestoreIdentity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def stale(self, name):
        path = self.root / name
        with path.open('xb') as output:
            output.write(b'synthetic')
        old = time.time() - 120
        os.utime(path, (old, old))
        return path

    def test_case_variants_depend_on_file_identity_not_spelling(self):
        stored = self.stale('restore-Current.sqlite3')
        active = self.root / 'restore-current.sqlite3'
        # On case-sensitive volumes the two names can be separate stale files.
        if not active.exists():
            self.stale(active.name)
        same = stored.samefile(active)
        other = self.stale('restore-unrelated.sqlite3')
        sweep_stale_restores(SimpleNamespace(path=active))
        self.assertTrue(active.exists())
        self.assertEqual(active.read_bytes(), b'synthetic')
        self.assertEqual(stored.exists(), same)
        self.assertFalse(other.exists())

    def test_another_name_for_the_open_file_is_not_an_orphan(self):
        active = self.stale('active.sqlite3')
        alias = self.root / 'restore-second-name.sqlite3'
        alias.hardlink_to(active)
        other = self.stale('restore-other.sqlite3')
        sweep_stale_restores(SimpleNamespace(path=active))
        self.assertTrue(alias.exists())
        self.assertTrue(alias.samefile(active))
        self.assertFalse(other.exists())

    def test_unknown_active_file_identity_skips_the_sweep(self):
        candidate = self.stale('restore-pending.sqlite3')
        with self.assertLogs('medical_admin.server', level='WARNING') as messages:
            sweep_stale_restores(SimpleNamespace(path=self.root / 'unavailable.sqlite3'))
        self.assertTrue(candidate.exists())
        self.assertNotIn(str(self.root), '\n'.join(messages.output))
