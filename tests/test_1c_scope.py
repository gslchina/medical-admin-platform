"""Source-scope checks in disposable Git histories."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import run_phase0 as runner


class Phase1CScope(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Synthetic')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        self.commit('marker', 'baseline')
        self.git('tag', 'baseline-before-overhaul')
        self.end_phase2 = self.commit('marker', 'phase2')

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.root, check=True,
                              capture_output=True, text=True, encoding='utf-8')

    def commit(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value, encoding='utf-8')
        self.git('add', '--', path)
        self.git('commit', '-qm', 'fixture')
        return self.git('rev-parse', 'HEAD').stdout.strip()

    def verify(self, base):
        with patch.multiple(runner, PHASE2_END=self.end_phase2, PHASE1C_BASE=base):
            return runner.verify_source_scope(self.git)

    def test_rejects_early_db_even_if_later_reverted(self):
        self.commit('medical_admin/db.py', 'early')
        self.git('rm', '--', 'medical_admin/db.py')
        self.git('commit', '-qm', 'remove synthetic file')
        with self.assertRaisesRegex(AssertionError, 'Outside'):
            self.verify(self.commit('marker', 'start'))

    def test_accepts_six_exact_additions_after_base(self):
        base = self.commit('marker', 'start')
        for name in ('db', 'schema', 'office', 'excel', 'metrics', 'migrations'):
            self.commit('medical_admin/' + name + '.py', name)
        self.verify(base)

    def test_rejects_unlisted_source_after_base(self):
        base = self.commit('marker', 'start')
        self.commit('medical_admin/other.py', 'unapproved')
        with self.assertRaisesRegex(AssertionError, 'Outside'):
            self.verify(base)

    def test_rejects_unrelated_and_reversed_bases(self):
        base = self.commit('marker', 'start')
        with self.assertRaisesRegex(AssertionError, 'ancestor'):
            self.verify(self.git('rev-parse', 'baseline-before-overhaul').stdout.strip())
        self.git('checkout', '-q', '--detach', self.end_phase2)
        with self.assertRaisesRegex(AssertionError, 'ancestor'):
            self.verify(base)

    def test_locked_file_after_base_still_rejected(self):
        original = subprocess.check_output
        locked = 'tests/test_phase2_scope.py'

        def frozen_history(command, **kwargs):
            if command[1:3] == ['log', '--full-history'] and locked in command:
                return b'synthetic-change-after-1c-base\n'
            return original(command, **kwargs)

        with patch.object(subprocess, 'check_output', frozen_history):
            with self.assertRaisesRegex(AssertionError, 'Frozen'):
                runner.phase1_protection()
