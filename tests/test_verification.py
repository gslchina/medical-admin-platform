"""Development runner checks with source-only disposable Git fixtures."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_build
from tools import coordination, verify
from tools.impact import CONTRACTS, impact


class Verification(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='维护样本 ')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / 'source'
        self.root.mkdir()
        self.copy = self.root.parent / 'copy'
        self.git('init', '--quiet', '--template=')
        self.git('config', 'core.autocrlf', 'true')
        self.write('medical_admin/start.py', b'base\r\n')
        self.write('tests/test_sample.py', b'test\r\n')
        self.git('add', 'medical_admin/start.py', 'tests/test_sample.py')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=example@invalid',
                 'commit', '--no-gpg-sign', '-qm', 'synthetic baseline')

    def git(self, *args, where=None):
        return subprocess.check_output(['git', '--no-optional-locks', *args],
                                       cwd=where or self.root, stderr=subprocess.PIPE)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_snapshot_keeps_staged_unstaged_untracked_and_deleted_separate(self):
        self.write('medical_admin/start.py', b'staged\r\n')
        self.git('add', 'medical_admin/start.py')
        self.write('medical_admin/start.py', b'local\r\n')
        self.write('medical_admin/added.py', b'new\n')
        (self.root / 'tests/test_sample.py').rename(self.root / 'tests/test_renamed.py')
        index = (self.root / '.git/index').read_bytes()
        info = verify.snapshot(self.root, self.copy)
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.git('rev-parse', 'HEAD', where=self.copy))
        self.assertEqual(self.git('ls-files', '--stage'), self.git('ls-files', '--stage', where=self.copy))
        self.assertEqual(self.git('status', '--porcelain'), self.git('status', '--porcelain', where=self.copy))
        self.assertEqual((self.copy / 'medical_admin/start.py').read_bytes(), b'local\r\n')
        self.assertEqual(index, (self.root / '.git/index').read_bytes())
        self.assertEqual(set(info['files']), {'medical_admin/start.py', 'medical_admin/added.py',
                                              'tests/test_renamed.py'})
        self.assertEqual(info['digest'], verify.version(self.root)['digest'])
        self.write('medical_admin/added.py', b'changed\n')
        self.assertNotEqual(info['digest'], verify.version(self.root)['digest'])
        with self.assertRaises(FileExistsError):
            verify.snapshot(self.root, self.copy)

    def test_private_links_and_unknown_application_input_are_never_copied(self):
        for name in ('medical_admin/local-config.json', 'medical_admin/auth.json',
                     'medical_admin/data/example.py', 'tests/attachments/x.js', 'tools/.cache/x.py',
                     'tests/example.db', 'scripts/unknown.local.json', 'tools/backups/x.py'):
            self.assertFalse(verify.allowed(name), name)
        self.write('tests/run.log', b'fixture')
        self.write('scripts/local-config.json', b'fixture')
        self.write('docs/unrelated.md', b'fixture')
        verify.snapshot(self.root, self.copy)
        self.assertFalse((self.copy / 'scripts/local-config.json').exists())
        self.assertFalse((self.copy / 'tests/run.log').exists())
        self.assertFalse((self.copy / 'docs/unrelated.md').exists())
        self.write('medical_admin/unexpected.dat', b'fixture')
        with self.assertRaisesRegex(ValueError, 'unexpected.dat'):
            verify.version(self.root)

    def test_unreviewed_baseline_artifacts_are_not_copied(self):
        self.write('docs/phase0/synthetic.json', b'{}')
        with self.assertRaisesRegex(ValueError, 'protected baseline'):
            verify.version(self.root)

    def test_snapshot_uses_checkout_line_endings_without_external_overrides(self):
        with patch.dict(os.environ, GIT_CONFIG_COUNT='0', GIT_CONFIG_NOSYSTEM='1',
                        GIT_CONFIG_GLOBAL=os.devnull):
            verify.snapshot(self.root, self.copy)
            self.assertEqual(self.git('config', '--local', '--get', 'core.autocrlf', where=self.copy),
                             b'true\n')
            self.assertEqual(self.git('status', '--porcelain', where=self.copy), b'')

    def test_source_links_are_rejected_before_read(self):
        try:
            (self.root / 'tools').symlink_to(self.root / 'tests', target_is_directory=True)
        except OSError:
            self.skipTest('Symlinks unavailable')
        with self.assertRaises(ValueError):
            verify.version(self.root)

    def test_dirty_or_untracked_python_cannot_be_a_committed_delivery(self):
        with patch.object(verify, 'PORTABLE_REQUIRED', ('medical_admin/start.py',)):
            self.assertEqual(verify.version(self.root)['delivery_changes'], [])
            self.write('medical_admin/added.py', b'new\n')
            self.write('medical_admin/start.py', b'same index, changed worktree\n')
            self.assertEqual(verify.version(self.root)['delivery_changes'],
                             ['medical_admin/added.py', 'medical_admin/start.py'])
            self.git('add', 'medical_admin/added.py')
            self.write('medical_admin/added.py', b'two\n')
            self.assertIn('medical_admin/added.py', verify.version(self.root)['delivery_changes'])

    def test_portable_builder_detects_new_python_before_selecting_head(self):
        path = check_build.ROOT / 'scripts/build-windows-portable.py'
        spec = importlib.util.spec_from_file_location('portable_fixture', path)
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        builder.ROOT = self.root
        builder.PORTABLE_REQUIRED = ('medical_admin/start.py',)
        self.assertEqual(list(builder.app_files()), [('medical_admin/start.py', b'base\r\n')])
        self.write('medical_admin/before_commit.py', b'new\r\n')
        with self.assertRaisesRegex(ValueError, 'before_commit.py'):
            list(builder.app_files())
        self.git('add', 'medical_admin/before_commit.py')
        with self.assertRaisesRegex(ValueError, 'before_commit.py'):
            list(builder.app_files())

    def test_no_cases_cannot_pass_a_focused_check(self):
        command = [sys.executable, '-B', '-m', 'unittest', '-v', 'test_sample']
        self.write('test_sample.py', b'# no cases\n')
        with patch('builtins.print'):
            status = verify.execute([command], self.root, self.copy, dict(os.environ))
        self.assertNotEqual(status, [0])
        self.assertIn('Ran 0 tests', (self.copy / '1.log').read_text(encoding='utf-8'))

    def test_full_plan_has_one_protected_runner_and_both_independent_checks(self):
        commands = verify.commands('all')
        self.assertEqual(commands[0], [sys.executable, '-B', 'tools/run_phase0.py', '--suite', 'all'])
        self.assertEqual(len(commands), 3)
        self.assertIn(['node', '--test', 'tests/qc_suggest.test.js'], commands)
        self.assertIn([sys.executable, '-B', 'tests/browser_qc_portal.py', '--channel', 'chrome'], commands)
        self.assertNotIn('--update-baseline', str(commands))
        self.assertNotIn('search.test.js', str(commands))
        for group in ('modules', 'lifecycle', 'package'):
            self.assertTrue(verify.commands(group))
            self.assertNotIn('--suite', str(verify.commands(group)))

    def test_failed_main_suite_does_not_hide_or_cancel_supplementary_results(self):
        results = [subprocess.CompletedProcess([], n) for n in (1, 0, 2)]
        with patch.object(subprocess, 'run', side_effect=results) as run, patch('builtins.print'):
            statuses = verify.execute(verify.commands('all'), self.root, self.copy, {})
        self.assertEqual(statuses, [1, 0, 2])
        self.assertEqual(run.call_count, 3)

    def test_platform_build_pins_use_existing_versions(self):
        self.assertEqual(check_build.build_pins('darwin'), {'pyinstaller': '6.22.3', 'playwright': '1.66.1'})
        self.assertEqual(check_build.build_pins('win32'), {'pyinstaller': '6.11.1', 'playwright': '1.66.1'})
        for script in ('build-windows.ps1', 'build-macos.sh'):
            source = (check_build.ROOT / 'scripts' / script).read_text(encoding='utf-8-sig')
            self.assertIn('scripts/requirements-build.txt', source)
            self.assertNotIn('playwright==', source)
            self.assertNotIn('pyinstaller==', source)

    def test_contract_impact_recommends_real_groups_without_reserving_consumers(self):
        for label, (sources, areas, groups) in CONTRACTS.items():
            for path in sources:
                result = impact([path])
                self.assertIn(label, result['interfaces'])
                self.assertTrue(set(areas).issubset(result['areas']))
                for group in groups:
                    self.assertTrue(verify.commands(group))
        self.assertEqual(impact(['medical_admin/static/office.js'])['interfaces'], [])
        self.assertEqual(impact(['medical_admin/static/quality.js'])['interfaces'], [])
        self.assertIn('all', impact(['medical_admin/future.py'])['groups'])
        self.assertIn('test_coordination', verify.GROUPS['coordination'])

    def setup_check(self):
        env = patch.dict(os.environ, T3CODE_THREAD_ID='synthetic-check')
        env.start()
        self.addCleanup(env.stop)
        self.board = coordination.Board(self.root)
        args = coordination.parser().parse_args(['start', 'feature', 'tools/demo.py', '--goal', '合成验证'])
        self.board.change(args)
        self.folder = self.root.parent / 'medical-verify-synthetic'
        (self.folder / 'logs').mkdir(parents=True)
        for path in ('inputs.json', 'results.json', 'logs/1.log'):
            (self.folder / path).write_text('synthetic', encoding='utf-8')
        self.signature = verify.signature(verify.version(self.root), verify.commands('coordination'))

    def test_only_same_version_and_complete_evidence_can_be_reused(self):
        self.setup_check()
        def compare(**overrides):
            with patch.object(tempfile, 'gettempdir', return_value=str(self.root.parent)):
                return verify.compare(self.board, 'coordination', dict(self.signature, **overrides))
        self.assertFalse(compare()['match'])
        number = self.board.begin_check('feature', None, 'coordination', self.signature, self.folder.name)
        self.assertFalse(compare()['match'])
        with self.assertRaises(coordination.Conflict):
            self.board.begin_check('feature', None, 'coordination', self.signature, self.folder.name)
        self.board.end_check(number, [0], verify.proof(self.folder, 'coordination'))
        self.assertTrue(compare()['match'])
        for field in ('head', 'index', 'digest', 'environment', 'commands'):
            with self.subTest(field=field):
                self.assertFalse(compare(**{field: 'different'})['match'])
        self.write('medical_admin/untracked.py', b'changed')
        other = verify.signature(verify.version(self.root), verify.commands('coordination'))
        self.assertFalse(compare(**other)['match'])
        (self.folder / 'logs/1.log').write_text('replaced', encoding='utf-8')
        self.assertFalse(compare()['match'])
        (self.folder / 'logs').rename(self.folder / 'old')
        self.assertFalse(compare()['match'])

    def test_new_failure_and_interrupted_checks_cannot_reuse_earlier_success(self):
        self.setup_check()
        def start():
            return self.board.begin_check('feature', None, 'coordination', self.signature, self.folder.name)
        proof = verify.proof(self.folder, 'coordination')
        self.board.end_check(start(), [0], proof)
        self.board.end_check(start(), [1], proof)
        self.assertEqual([r['statuses'] for r in self.board.status('feature')['checks']], [[0], [1]])
        self.assertFalse(verify.compare(self.board, 'coordination', self.signature)['match'])
        old = start()
        for action in (['finish', '--evidence', 'docs/result.md'], ['pause']):
            self.write('docs/result.md', b'synthetic')
            with self.assertRaises(coordination.Conflict):
                self.board.change(coordination.parser().parse_args([action[0], 'feature', *action[1:],
                                                                    '--note', '进程未核实']))
        args = coordination.parser().parse_args(['pause', 'feature', '--note', '中断已核实', '--stopped'])
        paused = self.board.change(args)
        self.assertEqual(self.board.status('feature')['checks'][-1]['statuses'], [])
        with self.assertRaises(coordination.Conflict):
            self.board.end_check(old, [0], proof)
        self.board.change(coordination.parser().parse_args(['resume', 'feature', '--at', str(paused['rev'])]))
        self.assertGreater(start(), old)

    def test_linked_worktree_shares_reservations_but_cannot_silently_resume_missing_work(self):
        self.setup_check()
        self.write('tools/demo.py', b'uncommitted')
        self.board.change(coordination.parser().parse_args(['checkpoint', 'feature', '--note', '有未提交工作']))
        # Only a disposable test repository is involved. No project branch or checkout is created.
        self.git('worktree', 'add', '--quiet', '--detach', '--no-checkout', str(self.copy), 'HEAD')
        other = coordination.Board(self.copy)
        self.assertEqual(self.board.file, other.file)
        self.assertNotEqual(self.board.workspace, other.workspace)
        self.assertEqual(other.plan(['tools/demo.py'])['conflicts'][0]['id'], 'feature')
        with self.assertRaises(coordination.Conflict):
            other.guard('feature', ['tools/demo.py'], None)
        result = self.board.change(coordination.parser().parse_args(['pause', 'feature', '--note', '待核对']))
        self.assertCountEqual(other.status('feature')['changed'], ['tools/demo.py', '工作区'])
        with self.assertRaises(coordination.Conflict):
            other.change(coordination.parser().parse_args(['resume', 'feature', '--at', str(result['rev'])]))

    def test_evidence_proof_does_not_follow_links(self):
        self.setup_check()
        (self.folder / 'logs').rename(self.folder / 'moved')
        try:
            (self.folder / 'logs').symlink_to(self.folder / 'moved', target_is_directory=True)
        except OSError:
            self.skipTest('Links unavailable')
        with self.assertRaises(ValueError):
            verify.proof(self.folder, 'coordination')

    def test_same_version_full_run_lists_covered_modules_without_claiming_a_group_ran(self):
        self.setup_check()
        info = verify.version(self.root)
        full = verify.signature(info, verify.commands('all'))
        for name in ('2.log', '3.log'):
            (self.folder / 'logs' / name).write_text('synthetic', encoding='utf-8')
        report = self.folder / 'source/tools/.cache/phase0/RESULTS-all.json'
        report.parent.mkdir(parents=True)
        cases = ['test_coordination.Case.test_a', 'test_dev_check.Case.test_b', 'test_verification.Case.test_c']
        def register(row):
            report.write_text(json.dumps({'test_*.py': row}), encoding='utf-8')
            number = self.board.begin_check('feature', None, 'all', full, self.folder.name)
            self.board.end_check(number, [0, 0, 0], verify.proof(self.folder, 'all'))
        def inspect():
            with patch.object(tempfile, 'gettempdir', return_value=str(self.root.parent)):
                return verify.check_group(self.board, 'coordination', info)
        register(dict(executed=cases, skipped=[[cases[0], 'platform']]))
        self.assertNotIn('coverage', inspect())
        register(dict(executed=cases, failures=[[cases[1], 'known failure']]))
        self.assertNotIn('coverage', inspect())
        register(dict(executed=cases))
        result = inspect()
        self.assertFalse(result['match'])
        self.assertEqual(result['coverage'], dict.fromkeys(verify.GROUPS['coordination'], 1))
        number = self.board.begin_check('feature', None, 'coordination', self.signature, self.folder.name)
        self.board.end_check(number, [1], None)
        self.assertNotIn('coverage', inspect())

    def test_working_copy_change_during_run_preserves_success_only_for_the_snapshot(self):
        self.setup_check()
        output = self.root.parent / 'medical-verify-live'
        output.mkdir()
        def execute(plan, source, logs, env):
            self.assertEqual((source / 'medical_admin/start.py').read_bytes(), b'base\r\n')
            self.write('medical_admin/start.py', b'new work\n')
            logs.mkdir()
            (logs / '1.log').write_text('synthetic pass', encoding='utf-8')
            return [0]
        with (patch.object(verify, 'ROOT', self.root),
              patch.object(tempfile, 'mkdtemp', return_value=str(output)),
              patch.object(verify, 'execute', side_effect=execute),
              patch.object(sys, 'argv', ['verify.py', 'coordination', '--task', 'feature']),
              patch('builtins.print')):
            self.assertEqual(verify.main(), 1)
        check = self.board.status('feature')['checks'][-1]
        self.assertEqual(check['statuses'], [0])
        self.assertNotEqual(check['digest'], verify.version(self.root)['digest'])
