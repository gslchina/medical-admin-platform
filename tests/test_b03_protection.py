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


class LayoutProtection(unittest.TestCase):
    def exercise(self, fault=None):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            workflow = 'tests/browser_workflow.py'
            headers = 'tests/browser_dashboard_headers.py'
            registry = 'docs/phase0/APPROVED_TEST_CHANGES.json'
            differences = 'tests/phase0_known_differences.json'
            selfcheck = 'tests/test_b03_protection.py'
            output_test = 'tests/browser_output_security.py'
            locked = [workflow, headers]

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

            def manifest(scope='fixture'):
                return json.dumps({'scope': scope, 'files': [
                    {'path': path, 'sha256': hashlib.sha256((root/path).read_bytes()).hexdigest()} for path in locked
                ]})+'\n'

            git('init', '-q')
            for index, path in enumerate(locked):
                write(path, f'{index}\nold\nunchanged\n')
            write(registry, manifest())
            write(differences, 'old difference\n')
            write(output_test, 'existing unlocked test\n')
            second = commit(workflow, headers, registry, differences, output_test)
            write(differences, 'new difference\n')
            write(selfcheck, 'historical selfcheck\n')
            handoff = commit(differences, selfcheck)
            history = {(status, path): git('rev-parse', handoff+':'+path)
                for status, path in (('M', differences), ('A', selfcheck))}
            for index, path in enumerate(locked):
                tail = 'changed' if fault == 'outside' and path == workflow else 'unchanged'
                write(path, f'{index}\nreplacement\n{tail}\n')
            write(registry, manifest('changed' if fault == 'scope' else 'fixture'))
            changes = [workflow, headers, registry]
            if fault == 'extra':
                changes.append('tests/fifth.py')
                write(changes[-1], 'extra\n')
            third = commit(*changes)
            if fault in ('late', 'staged', 'worktree'):
                write(headers, 'late change\n')
                if fault == 'late':
                    commit(headers)
                elif fault == 'staged':
                    git('add', '--', headers)
                    write(headers, '1\nreplacement\nunchanged\n')
            if fault == 'allowed':
                write('tests/new_pressure.py', 'new test\n')
                write(selfcheck, 'extended selfcheck\n')
                write(output_test, 'updated unlocked test\n')
                commit('tests/new_pressure.py', selfcheck, output_test)
            block = hashlib.sha256(b'replacement\n').hexdigest()
            with patch.multiple(runner, ROOT=root,
                                B03_BASE=handoff if fault == 'order' else second,
                                LAYOUT_HANDOFF=second if fault == 'order' else handoff,
                                LAYOUT_BASE=third, LAYOUT_HISTORY_BLOBS=history,
                                LAYOUT_BLOCKS={path: (2, block) for path in locked},
                                B03_HISTORY_BLOBS={}):
                runner.verify_layout_protection(locked)

    def test_normal_layout_chain(self):
        self.exercise()

    def test_new_unlocked_files_and_existing_unlocked_edits(self):
        self.exercise('allowed')

    def test_extra_path_between_layout_bases(self):
        with self.assertRaisesRegex(AssertionError, 'outside the approved layout paths'):
            self.exercise('extra')

    def test_locked_bytes_outside_layout_assertion(self):
        with self.assertRaisesRegex(AssertionError, 'outside the approved layout assertion'):
            self.exercise('outside')

    def test_registry_scope_change(self):
        with self.assertRaisesRegex(AssertionError, 'registry'):
            self.exercise('scope')

    def test_reversed_layout_bases(self):
        with self.assertRaisesRegex(AssertionError, 'ancestor'):
            self.exercise('order')

    def test_locked_change_after_layout_base(self):
        for fault in ('late', 'staged', 'worktree'):
            with self.subTest(fault=fault), self.assertRaisesRegex(AssertionError, 'Frozen'):
                self.exercise(fault)
