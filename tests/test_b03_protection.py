import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import run_phase0 as runner


class B03Protection(unittest.TestCase):
    def exercise(self, fault=None):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            workflow = 'tests/browser_workflow.py'
            registry = 'docs/phase0/APPROVED_TEST_CHANGES.json'
            paths = list(runner.B03_HISTORY_BLOBS)

            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, stderr=subprocess.PIPE).decode('utf-8').strip()

            def write(path, text):
                target = root / path
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(text.replace('\n', '\r\n').encode('utf-8'))

            def commit(*files):
                git('add', '--', *files)
                git('-c', 'user.name=Synthetic', '-c', 'user.email=fixture@example.invalid',
                    '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')
                return git('rev-parse', 'HEAD')

            def manifest():
                digest = hashlib.sha256((root / workflow).read_bytes()).hexdigest()
                return json.dumps({'scope': 'fixture', 'files': [{'path': workflow, 'sha256': digest}]}) + '\n'

            git('init', '-q')
            prefix = 'unchanged\n' * 191
            write(workflow, prefix + 'first\nsecond\nthird\ntail\n')
            write(registry, manifest())
            first = commit(workflow, registry)
            for name in paths:
                write(name, 'synthetic\n')
            historical = dict.fromkeys(paths, git('hash-object', '--path=' + paths[0], paths[0]))
            if fault == 'blob':
                write(paths[0], 'different\n')
            additions = list(paths)
            if fault == 'fifth':
                additions.append('tests/extra.py')
                write(additions[-1], 'extra\n')
            middle = commit(*additions)
            write(workflow, prefix + 'replacement\n' + ('bad tail\n' if fault == 'outside' else 'tail\n'))
            text = manifest()
            write(registry, text.replace('fixture', 'other') if fault == 'scope' else text)
            last = commit(workflow, registry)
            if fault in ('late', 'staged', 'working'):
                write(paths[0], 'later modification\n')
                if fault == 'late':
                    commit(paths[0])
                elif fault == 'staged':
                    git('add', '--', paths[0])
                    write(paths[0], 'synthetic\n')
            with patch.multiple(runner, ROOT=root, B03_FIRST=middle if fault == 'order' else first,
                                B03_HANDOFF=first if fault == 'order' else middle,
                                B03_BASE='0' * 40 if fault == 'missing' else last,
                                B03_BLOCK_SHA256=hashlib.sha256(b'replacement\n').hexdigest(), B03_HISTORY_BLOBS=historical):
                runner.verify_b03_protection([workflow])

    def test_normal(self):
        self.exercise()

    def test_missing_or_nonancestor(self):
        for fault in ('order', 'missing'):
            with self.subTest(fault=fault), self.assertRaisesRegex(AssertionError, 'ancestor'):
                self.exercise(fault)

    def test_registry_non_sha_change(self):
        with self.assertRaisesRegex(AssertionError, 'registry'):
            self.exercise('scope')

    def test_change_outside_b03(self):
        with self.assertRaisesRegex(AssertionError, 'outside B03'):
            self.exercise('outside')

    def test_frozen_after_base(self):
        for fault in ('late', 'staged', 'working'):
            with self.subTest(fault=fault), self.assertRaisesRegex(AssertionError, 'Frozen'):
                self.exercise(fault)

    def test_fifth_addition(self):
        with self.assertRaisesRegex(AssertionError, 'four additions'):
            self.exercise('fifth')

    def test_wrong_historical_blob(self):
        with self.assertRaisesRegex(AssertionError, 'historical blob'):
            self.exercise('blob')
