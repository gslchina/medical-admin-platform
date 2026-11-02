import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from medical_admin.db import Store
from medical_admin.server import default_data_dir


class ConnectionLifecycle(unittest.TestCase):
    def test_commit_rollback_and_close(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/'test.sqlite3')
            with store.connect() as connection:
                connection.execute("INSERT INTO meta VALUES('committed','yes')")
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute('SELECT 1')
            with self.assertRaisesRegex(ValueError, 'rollback'):
                with store.connect() as failed:
                    failed.execute("INSERT INTO meta VALUES('rolled_back','yes')")
                    raise ValueError('rollback')
            with self.assertRaises(sqlite3.ProgrammingError):
                failed.execute('SELECT 1')
            with store.connect() as check:
                self.assertEqual(check.execute("SELECT value FROM meta WHERE key='committed'").fetchone()[0], 'yes')
                self.assertIsNone(check.execute("SELECT value FROM meta WHERE key='rolled_back'").fetchone())
            # These operations fail on Windows if any database handle is still open.
            backup = store.backup(Path(folder)/'backups')
            backup.unlink()
            store.path.unlink()


class DataLocations(unittest.TestCase):
    def test_mac_bundle_data_survives_app_replacement(self):
        with patch.object(sys, 'platform', 'darwin'), patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(default_data_dir(), Path.home()/'Library'/'Application Support'/'MedicalAdmin')

    def test_windows_bundle_keeps_portable_data(self):
        with patch.object(sys, 'platform', 'win32'), patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', '/portable/MedicalAdmin.exe'):
            self.assertEqual(default_data_dir(), Path('/portable/data'))

    def test_source_keeps_existing_data_location(self):
        with patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(default_data_dir(), Path(__file__).resolve().parents[1]/'data')
