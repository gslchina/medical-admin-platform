"""Exercise the later exact-byte protection against synthetic Git history."""
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import check_phase0
import run_phase0 as runner


class OfficeStage2Protection(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(runner, ROOT=self.root))
        self.enterContext(patch.multiple(check_phase0, ROOT=self.root))
        self.git('init', '-q')
        self.git('config', 'core.autocrlf', 'true')
        self.path = 'tests/browser_office.py'
        self.target = self.root / self.path
        self.target.parent.mkdir()
        self.original = b'original assertion\r\n'
        self.reviewed = b'reviewed assertion\r\n'
        self.base = self.commit(self.original)

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root).decode('utf-8').strip()

    def commit(self, content):
        self.target.write_bytes(content)
        self.git('add', '--', self.path)
        self.git('-c', 'user.name=Synthetic', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'synthetic assertion')
        return self.git('rev-parse', 'HEAD')

    def verify(self, prior_history=()):
        return runner.verify_reviewed_test_update(check_phase0.git, self.path, self.base,
                                                  hashlib.sha256(self.reviewed).hexdigest(),
                                                  prior_history=prior_history)

    def test_only_the_reviewed_transition_is_accepted(self):
        prior = self.commit(b'previously approved assertion\r\n')
        reviewed_commit = self.commit(self.reviewed)
        self.assertEqual(self.verify(prior_history=(prior,)), reviewed_commit)
        self.commit(b'unapproved assertion\r\n')
        self.commit(self.reviewed)
        with self.assertRaisesRegex(AssertionError, 'history'):
            self.verify(prior_history=(prior,))

    def test_an_unreviewed_committed_payload_is_rejected(self):
        self.commit(b'unapproved assertion\r\n')
        with self.assertRaisesRegex(AssertionError, 'SHA-256'):
            self.verify()

    def test_staged_or_raw_worktree_changes_are_rejected(self):
        self.commit(self.reviewed)
        self.target.write_bytes(self.reviewed.replace(b'\r\n', b'\n'))
        with self.assertRaisesRegex(AssertionError, 'raw working-tree bytes'):
            self.verify()
        self.target.write_bytes(b'unapproved assertion\r\n')
        self.git('add', '--', self.path)
        self.target.write_bytes(self.reviewed)
        with self.assertRaisesRegex(AssertionError, 'Frozen'):
            self.verify()

    def test_office_stylesheet_is_allowed_only_after_the_source_boundary(self):
        self.git('tag', 'baseline-before-overhaul', self.base)
        source_boundary = self.commit(b'phase boundary\r\n')
        stylesheet = 'medical_admin/static/office.css'
        target = self.root / stylesheet
        target.parent.mkdir(parents=True)
        target.write_bytes(b'.office { display: block; }\r\n')
        self.git('add', '--', stylesheet)
        self.git('-c', 'user.name=Synthetic', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'synthetic office stylesheet')
        with patch.multiple(runner, PHASE2_END=self.base, PHASE1C_BASE=source_boundary):
            self.assertEqual(runner.verify_source_scope(check_phase0.git), {stylesheet})
        with patch.multiple(runner, PHASE2_END=self.base, PHASE1C_BASE=self.git('rev-parse', 'HEAD')):
            with self.assertRaisesRegex(AssertionError, 'Outside approved source scope'):
                runner.verify_source_scope(check_phase0.git)
