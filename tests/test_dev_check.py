"""Development preflight, using only disposable source trees and Git metadata."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / 'tools/dev_check.py'


class DevelopmentPreflight(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='开发预检 ')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.env = dict(os.environ, PYTHONIOENCODING='utf-8')
        for name in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR'):
            self.env.pop(name, None)
        self.git('init', '-q', '--template=')
        self.assertTrue(TOOL.is_file(), '缺少只读开发预检入口')
        for name in ('dev_check.py', 'coordination.py', 'impact.py'):
            self.write('tools/' + name, TOOL.with_name(name).read_text(encoding='utf-8'))
        self.write('tools/run_phase0.py', """
PHASE2_SOURCE = {'medical_admin/static/index.html'}
PHASE1C_SOURCE = PHASE2_SOURCE | {'medical_admin/db.py'}
INTEGRATED_SOURCE = PHASE1C_SOURCE | {'medical_admin/covered.py'}
raise RuntimeError('预检不得执行运行器')
""")
        self.write('requirements.txt', '')
        self.write('medical_admin/static/index.html', """
<a href="#home">其他</a><nav id="nav">
<a href="#home"><svg></svg>首页</a><a href="#other">资源</a>
</nav><nav id="account"><a href="#exit">离开</a></nav>
""")
        self.write('tests/browser_workflow.py', """
class WorkflowBrowser:
    A3_LINKS = [('首页', 'home'), ('资源', 'other')]
raise RuntimeError('预检不得导入浏览器测试')
""")
        self.write('tests/browser_workbench_navigation.py',
                   "LINKS = [('首页', 'home'), ('资源', 'other')]")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding='utf-8')

    def git(self, *args):
        subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True, env=self.env)

    def inspect(self, *args, code=1):
        result = subprocess.run([sys.executable, '-B', 'tools/dev_check.py', '--json', *args],
                                cwd=self.root, capture_output=True, text=True, encoding='utf-8',
                                env=self.env)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_distinguishes_staged_untracked_and_planned_without_touching_index(self):
        self.write('medical_admin/已暂存.py', 'pass')
        self.git('add', '--', 'medical_admin/已暂存.py')
        self.write('medical_admin/已暂存.py', 'pass # changed')
        self.write('medical_admin/未跟踪.py', 'pass')
        self.write('medical_admin/db.py', 'pass')
        self.write('qc_portal/shared.py', 'pass')
        index = self.root / '.git/index'
        before = (index.read_bytes(), index.stat().st_mtime_ns)
        report = self.inspect('--plan', 'medical_admin/拟新增.py', '--plan', 'medical_admin/covered.py')
        self.assertEqual(report['changes']['staged'], ['medical_admin/已暂存.py'])
        self.assertEqual(report['changes']['modified'], ['medical_admin/已暂存.py'])
        self.assertIn('medical_admin/未跟踪.py', report['changes']['untracked'])
        self.assertIn('qc_portal/shared.py', report['changes']['untracked'])
        self.assertCountEqual(report['outside_scope'], [
            'medical_admin/已暂存.py', 'medical_admin/未跟踪.py', 'medical_admin/拟新增.py'])
        self.assertEqual(before, (index.read_bytes(), index.stat().st_mtime_ns))
        self.assertFalse((self.root / 'medical_admin/拟新增.py').exists())
        self.assertFalse((self.root / 'tools/.cache').exists())

    def test_detects_navigation_drift_even_when_counts_match(self):
        self.write('tests/browser_workbench_navigation.py',
                   "LINKS = [('资源', 'other'), ('首页', 'home')]")
        report = self.inspect()
        self.assertEqual(report['navigation']['sidebar'], 2)
        self.assertEqual(report['navigation']['different'], ['tests/browser_workbench_navigation.py'])
        self.write('tests/browser_workflow.py', "class WorkflowBrowser:\n    A3_LINKS = [('首页','home')]")
        report = self.inspect()
        self.assertIn('tests/browser_workflow.py', report['navigation']['different'])

    def test_partial_history_and_missing_dependency_are_reported_together(self):
        self.write('requirements.txt', 'medical-missing-synthetic-distribution==1.2.3\n')
        report = self.inspect()
        self.assertFalse(report['history']['baseline'])
        self.assertIn('medical-missing-synthetic-distribution', ' '.join(report['problems']))
        self.assertEqual(report['navigation']['different'], [])
        self.assertEqual(report['outside_scope'], [])

    def test_unknown_source_expression_is_incomplete_and_never_executed(self):
        self.write('tools/run_phase0.py', "INTEGRATED_SOURCE = open('side-effect', 'w')")
        report = self.inspect(code=2)
        self.assertIn('tools/run_phase0.py', ' '.join(report['errors']))
        self.assertFalse((self.root / 'side-effect').exists())

    def test_source_symlink_is_not_followed(self):
        path = self.root / 'tests/browser_workflow.py'
        path.rename(path.with_suffix('.fixture'))
        try:
            path.symlink_to(path.with_suffix('.fixture'))
        except OSError:
            self.skipTest('系统未允许建立测试软链接')
        report = self.inspect(code=2)
        self.assertIn('tests/browser_workflow.py', ' '.join(report['errors']))

    def test_standalone_tests_are_separated_from_runner_entries(self):
        runner = self.root / 'tools/run_phase0.py'
        with runner.open('a', encoding='utf-8') as stream:
            stream.write("commands = ['tests/browser_smoke.py', 'tests/normal.test.js']\n")
        self.write('tests/normal.test.js', '')
        self.write('tests/extra.test.js', '')
        self.write('tests/browser_smoke.py', 'def main(): pass')
        self.write('tests/browser_extra.py', "def main(): raise RuntimeError('不运行')")
        self.write('tests/browser_unit.py', 'class Cases(unittest.TestCase): pass')
        report = self.inspect()
        self.assertEqual(report['supplemental'], ['tests/browser_extra.py', 'tests/extra.test.js'])

    def test_invalid_plan_and_missing_git_are_not_silent_successes(self):
        report = self.inspect('--plan', 'medical_admin/../other.py', code=2)
        self.assertIn('--plan', ' '.join(report['errors']))
        (self.root / '.git').rename(self.root / 'synthetic-git')
        report = self.inspect(code=2)
        self.assertIn('Git', ' '.join(report['errors']))
        self.assertEqual(report['navigation']['sidebar'], 2)

    def test_missing_navigation_is_not_reported_as_a_zero_item_menu(self):
        self.write('medical_admin/static/index.html', '<nav id="other"></nav>')
        report = self.inspect(code=2)
        self.assertIn('medical_admin/static/index.html', ' '.join(report['errors']))

    def test_early_warning_includes_staged_guard_and_phase_zero_paths(self):
        self.git('add', '--', 'tools/run_phase0.py')
        self.write('docs/phase0/synthetic.md', 'synthetic')
        self.write('docs/phase9/synthetic.md', 'synthetic')
        report = self.inspect()
        self.assertEqual(report['review_paths'], ['docs/phase0/synthetic.md', 'tools/run_phase0.py'])

    def test_later_test_approvals_are_read_from_runner_constants(self):
        with (self.root / 'tools/run_phase0.py').open('a', encoding='utf-8') as stream:
            stream.write("OFFICE_TEST_APPROVALS = {'tests/test_later.py': ('digest', ())}\n"
                         "def main(): return 'tests/test_ordinary.py'\n")
        self.write('tests/test_later.py', '')
        self.write('tests/test_ordinary.py', '')
        report = self.inspect()
        self.assertIn('tests/test_later.py', report['review_paths'])
        self.assertNotIn('tests/test_ordinary.py', report['review_paths'])

    def test_unverifiable_quality_base_cannot_grant_current_permissions(self):
        with (self.root / 'tools/run_phase0.py').open('a', encoding='utf-8') as stream:
            stream.write("QUALITY_BASE = '0000000000000000000000000000000000000000'\n")
        report = self.inspect('--plan', 'medical_admin/covered.py', code=2)
        self.assertIn('QUALITY_BASE', ' '.join(report['errors']))

    def test_report_omits_local_configuration_and_cache_without_relying_on_gitignore(self):
        self.write('medical_admin/local-config.json', '{}')
        self.write('tools/.cache/phase0/previous.json', '{}')
        self.write('tests/synthetic.local.json', '{}')
        report = self.inspect()
        self.assertEqual(report['outside_scope'], [])
        for path in ('local-config.json', '.cache/', 'synthetic.local.json'):
            self.assertNotIn(path, json.dumps(report))

    def test_other_git_context_cannot_redirect_the_preflight(self):
        self.env['GIT_DIR'] = str(self.root / 'not-our-git')
        report = self.inspect()
        self.assertIn('tools/dev_check.py', report['changes']['untracked'])

    def test_preflight_reports_contract_conflict_without_claiming_or_touching_metadata(self):
        before = set((self.root / '.git').iterdir())
        self.assertEqual(self.inspect()['coordination']['tasks'], [])
        self.assertEqual(set((self.root / '.git').iterdir()), before)
        subprocess.run([sys.executable, '-B', 'tools/coordination.py', 'start', 'routing',
                        'medical_admin/static/workspaces.js', '--goal', '合成演练', '--owner', 'a'],
                       env={k: v for k, v in self.env.items() if k not in ('CODEX_THREAD_ID', 'T3CODE_THREAD_ID')},
                       cwd=self.root, check=True, capture_output=True)
        board = self.root / '.git/workbench-coordination.sqlite3'
        before = (board.stat().st_mtime_ns, board.read_bytes())
        report = self.inspect('--plan', 'medical_admin/static/index.html')
        self.assertEqual(report['coordination']['conflicts'],
                         [dict(id='routing', paths=[], interfaces=['navigation'])])
        self.assertIn('routing', ' '.join(report['problems']))
        self.assertEqual(self.inspect('--plan', 'medical_admin/covered.py')['coordination']['conflicts'], [])
        self.assertEqual((board.stat().st_mtime_ns, board.read_bytes()), before)

    def test_bad_board_is_not_an_empty_or_unoccupied_workspace(self):
        self.write('.git/workbench-coordination.sqlite3', 'synthetic invalid board')
        report = self.inspect(code=2)
        self.assertIn('协作', ' '.join(report['errors']))
        self.assertIsNone(report['coordination'])
        self.assertEqual(report['navigation']['different'], [])
