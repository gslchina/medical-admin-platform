"""Only disposable repositories and synthetic development notes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1] / 'tools'
ROUTE = 'medical_admin/static/workspaces.js'
OFFICE = 'medical_admin/static/office.js'
QUALITY = 'medical_admin/static/quality.js'


class Coordination(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='协作演练 ')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONPATH='')
        for key in ('T3CODE_THREAD_ID', 'CODEX_THREAD_ID', 'GIT_DIR', 'GIT_COMMON_DIR',
                    'GIT_INDEX_FILE', 'GIT_WORK_TREE'):
            self.env.pop(key, None)
        self.git('init', '-q', '--template=')
        (self.root / 'tools').mkdir()
        for name in ('coordination.py', 'impact.py', 'dev_check.py'):
            shutil.copyfile(TOOLS / name, self.root / 'tools' / name)
        self.write(OFFICE, 'first')
        self.write('docs/phase14/check.md', 'synthetic evidence')

    def git(self, *args):
        return subprocess.check_output(['git', '--no-optional-locks', *args],
                                       cwd=self.root, env=self.env)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def command(self, *args, owner='a'):
        return [sys.executable, '-B', 'tools/coordination.py', *map(str, args), '--json',
                *(['--owner', owner] if owner else [])]

    def call(self, *args, owner='a', code=0):
        result = subprocess.run(self.command(*args, owner=owner), cwd=self.root, env=self.env,
                                capture_output=True, text=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def start(self, name='office', *paths, owner='a', code=0):
        return self.call('start', name, *(paths or (OFFICE,)), '--goal', '演练 ' + name,
                         owner=owner, code=code)

    def test_read_only_before_and_after_first_claim(self):
        before = set((self.root / '.git').iterdir())
        self.assertEqual(self.call('status', owner=None)['tasks'], [])
        self.assertEqual(self.call('plan', ROUTE)['conflicts'], [])
        self.assertEqual(set((self.root / '.git').iterdir()), before)
        self.assertFalse((self.root / ROUTE).exists())
        self.start()
        entries = {p: p.stat().st_mtime_ns for p in (self.root / '.git').iterdir()}
        self.assertEqual(self.call('status')['tasks'][0]['id'], 'office')
        self.call('plan', OFFICE, code=1)
        self.assertEqual({p: p.stat().st_mtime_ns for p in (self.root / '.git').iterdir()}, entries)
        self.assertNotIn(b'coordination.sqlite', self.git('status', '--porcelain', '-z'))

    def test_concurrent_first_claim_has_one_winner_and_no_partial_reservation(self):
        procs = [subprocess.Popen(self.command('start', name, ROUTE, path, '--goal', name, owner=name),
                                  cwd=self.root, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for name, path in [('office', OFFICE), ('quality', QUALITY)]]
        outputs = [proc.communicate(timeout=20) for proc in procs]
        self.assertCountEqual([p.returncode for p in procs], [0, 1], outputs)
        tasks = self.call('status')['tasks']
        self.assertEqual(len(tasks), 1)
        name, path = ('quality', QUALITY) if tasks[0]['id'] == 'office' else ('office', OFFICE)
        self.start(name, path, owner=name)
        self.assertEqual(len(self.call('status')['tasks']), 2)

    def test_contract_and_file_collisions_are_distinct_and_expansion_is_atomic(self):
        self.start('routing', ROUTE)
        self.start('office', OFFICE, owner='b')
        self.call('extend', 'office', QUALITY, 'medical_admin/static/index.html', owner='b', code=1)
        self.assertEqual(self.call('status', 'office')['task']['paths'], [OFFICE])
        self.start('quality', QUALITY, owner='c')
        self.call('start', 'shared', 'tools/demo.py', '--goal', '共享路由',
                  '--interface', 'navigation', owner='d', code=1)
        self.call('guard', 'routing', ROUTE)
        self.call('guard', 'routing', QUALITY, code=1)
        self.call('guard', 'routing', ROUTE, owner='b', code=1)
        self.call('plan', ROUTE.upper().replace('MEDICAL_ADMIN', 'medical_admin'), code=1)

    def test_pause_resume_drift_decision_and_done(self):
        task = self.start()
        self.start('office', QUALITY, owner='b', code=1)
        self.call('decision', 'office', 'shared', '--state', 'deferred', '--note', '暂缓',
                  '--source', 'docs/phase14/check.md')
        paused = self.call('pause', 'office', '--note', '保留改动，下一步核对脚本')
        self.call('resume', 'office', '--at', task['rev'], owner='b', code=1)
        self.write(OFFICE, 'second')
        review = self.call('status', 'office')
        self.assertEqual(review['changed'], [OFFICE])
        self.call('resume', 'office', '--at', paused['rev'], owner='b', code=1)
        self.start('other', OFFICE, owner='c')
        self.call('resume', 'office', '--at', paused['rev'], '--reviewed', review['review'], owner='b', code=1)
        self.call('pause', 'other', '--note', '已让出', owner='c')
        self.write(OFFICE, 'changed again')
        self.call('resume', 'office', '--at', paused['rev'], '--reviewed', review['review'], owner='b', code=1)
        review = self.call('status', 'office')
        self.call('resume', 'office', '--at', paused['rev'], '--reviewed', review['review'], owner='b')
        self.call('checkpoint', 'office', '--note', '原会话不能再写', code=1)
        self.call('finish', 'office', '--note', '自查结束', '--evidence', 'docs/phase14/check.md', owner='b')
        self.call('guard', 'office', OFFICE, owner='b', code=1)
        self.start('office', QUALITY, code=1)
        result = self.call('status', 'office')
        self.assertEqual(result['task']['state'], 'done')
        self.assertEqual(result['task']['note'], '自查结束')
        self.assertEqual(self.call('status')['decisions'][0]['state'], 'deferred')
        self.assertEqual([x['action'] for x in result['history']],
                         ['start', 'decision', 'pause', 'resume', 'finish'])
        history = self.call('plan', OFFICE)['related']
        self.assertCountEqual([t['id'] for t in history], ['office', 'other'])

    def test_duplicate_goal_and_decision_conflicts_require_inspecting_the_latest_record(self):
        self.start()
        self.call('start', 'alias', QUALITY, '--goal', '演练  office', owner='b', code=1)
        self.start('quality', QUALITY, owner='b')
        self.write('MASTER_SPEC.md', 'synthetic rules')
        original = self.call('decision', 'office', 'flow', '--state', 'deferred', '--note', '暂缓',
                             '--source', 'MASTER_SPEC.md')
        change = ['decision', 'quality', 'flow', '--state', 'confirmed', '--note', '已确认',
                  '--source', 'docs/phase14/check.md']
        self.call(*change, owner='b', code=1)
        self.call(*change, '--replaces', original['rev'], owner='b')
        self.call(*change, '--replaces', original['rev'], owner='b', code=1)
        self.call('checkpoint', 'office', '--note', '后续进度')
        decisions = self.call('status')['decisions']
        self.assertEqual([d['state'] for d in decisions], ['confirmed'])
        self.assertEqual(decisions[0]['task'], 'quality')

    def test_extend_does_not_hide_drift_and_only_affected_paths_are_blocked(self):
        self.start()
        self.write(OFFICE, 'not checkpointed')
        self.call('extend', 'office', QUALITY)
        self.assertEqual(self.call('guard', 'office', OFFICE, code=1)['changed'], [OFFICE])
        self.call('guard', 'office', QUALITY)
        self.call('checkpoint', 'office', '--note', '已核对')
        self.call('guard', 'office', OFFICE, QUALITY)

    def test_database_links_and_non_database_are_never_replaced(self):
        marker = self.write('docs/marker.md', 'synthetic')
        board = self.root / '.git/workbench-coordination.sqlite3'
        try:
            board.symlink_to(marker)
        except OSError:
            self.skipTest('Links unavailable')
        self.start(code=2)
        self.call('status', code=2)
        self.assertEqual(marker.read_text(encoding='utf-8'), 'synthetic')
        board.rename(self.root / '.git/unused-link')
        board.write_bytes(b'this is not a database')
        self.start(code=2)
        self.assertEqual(board.read_bytes(), b'this is not a database')

    def test_interrupted_claim_does_not_expire_or_allow_stale_takeover(self):
        old = self.start()
        newer = self.call('checkpoint', 'office', '--note', '原会话还在运行')
        self.call('resume', 'office', '--at', newer['rev'], owner='b', code=1)
        self.call('takeover', 'office', '--at', old['rev'], '--reason', '已核对停止', owner='b', code=1)
        self.call('takeover', 'office', '--at', newer['rev'], '--reason', '已核对停止', owner='b')
        self.call('checkpoint', 'office', '--note', '旧修改', code=1)
        self.call('guard', 'office', OFFICE, owner='b')

    def test_no_implicit_owner_and_no_impersonation(self):
        self.start(owner=None, code=2)
        self.env['T3CODE_THREAD_ID'] = 'synthetic-first'
        self.start(owner=None)
        self.assertNotIn('synthetic-first', json.dumps(self.call('status', owner=None)))
        self.env['T3CODE_THREAD_ID'] = 'synthetic-second'
        self.call('guard', 'office', OFFICE, owner=None, code=1)
        self.call('checkpoint', 'office', '--note', '不能覆盖会话身份', owner='a', code=2)

    def test_rejects_invalid_paths_before_writing_or_reading_content(self):
        before = set((self.root / '.git').iterdir())
        for path in ('/tmp/x.py', '../tools/a.py', 'tools/../x.py', 'docs//a.md', '.git/config',
                     'tools/.cache/a.py', 'tools/secret.local.json', 'medical_admin/auth.json',
                     'docs/data/sample.py', 'docs/attachments/a.md', 'tests/BACKUPS/demo.py',
                     'scripts/example.sqlite3', 'tools/ab:c.py', 'docs/a.log', 'tests/*.py'):
            with self.subTest(path=path):
                self.start('invalid', path, code=2)
        self.assertEqual(set((self.root / '.git').iterdir()), before)

    def test_symlinks_and_changed_git_environment_are_rejected_or_ignored(self):
        self.env['GIT_DIR'] = str(self.root / 'unrelated')
        self.env['GIT_COMMON_DIR'] = str(self.root / 'other')
        try:
            (self.root / 'docs/link').symlink_to(self.root / 'tools', target_is_directory=True)
        except OSError:
            self.skipTest('Filesystem does not permit links')
        self.start('invalid', 'docs/link/a.md', code=2)
        self.start()
        self.assertFalse((self.root / 'other').exists())
        self.assertEqual(self.call('status')['tasks'][0]['id'], 'office')
