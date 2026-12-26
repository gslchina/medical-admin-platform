"""Synthetic path and history checks for the proposed quality source scope."""
from pathlib import Path
from subprocess import CompletedProcess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import run_phase0 as runner


QUALITY_FILES = {
    'medical_admin/quality.py', 'medical_admin/quality_cases.py', 'medical_admin/quality_vte.py',
    'medical_admin/static/quality.js', 'medical_admin/static/quality-ui.js',
    'medical_admin/static/quality-dispatch.js', 'medical_admin/static/quality.css',
}


class QualityScope(unittest.TestCase):
    def verify(self, *, stage=(), work=(), new=(), history=(), after_base=True, after_icon=False):
        def git(*args):
            text = ''
            if args[0] == 'merge-base':
                text = args[1]
            elif args[0] == 'rev-list':
                boundaries = ['phase1c', 'nine', 'quality', 'after'] if after_base else ['phase1c', 'nine', 'old']
                if after_base and after_icon:
                    boundaries.extend(['icon', 'latest'])
                index = boundaries.index(args[2].split('..')[0])
                text = '\n'.join(boundaries[index + 1:])
            elif args[0] == 'log':
                text = ''.join(f'@{commit}\n{name}\n' for commit, name in history)
            elif args[0] == 'diff':
                if '--cached' in args:
                    text = '\n'.join(stage)
                elif '..' not in args[1] and 'HEAD' not in args:
                    text = '\n'.join(work)
            elif args[0] == 'ls-files':
                self.assertTrue({'--others', '--exclude-standard', '-z', '--', 'medical_admin/'} <= set(args))
                text = ''.join(name + '\0' for name in new)
            else:
                self.fail(args)
            return CompletedProcess(args, 0, text, '')

        with patch.multiple(runner, PHASE1C_BASE='phase1c', NINE_COMMIT='nine',
                            QUALITY_BASE='quality', ICON_BASE='icon', create=True):
            return runner.verify_source_scope(git)

    def test_only_seven_additions_after_current_base(self):
        for entry in ('stage', 'work', 'new'):
            with self.subTest(entry=entry):
                self.assertEqual(self.verify(**{entry: QUALITY_FILES}), QUALITY_FILES)
        self.assertEqual(self.verify(history=[('after', name) for name in QUALITY_FILES]), QUALITY_FILES)

    def test_workspace_extraction_is_exact_and_not_retroactive(self):
        files = {'medical_admin/modules.py', 'medical_admin/static/workspaces.js'}
        self.assertEqual(runner.QUALITY_SOURCE - runner.TEN_SOURCE, QUALITY_FILES | files)
        for name in sorted(files):
            for entry in ('stage', 'work', 'new'):
                with self.subTest(entry=entry, name=name):
                    self.assertEqual(self.verify(**{entry: [name]}), {name})
                    with self.assertRaisesRegex(AssertionError, 'Outside'):
                        self.verify(after_base=False, **{entry: [name]})
                    with self.assertRaisesRegex(AssertionError, 'Outside'):
                        self.verify(**{entry: [name + '.copy']})
            for commit in ('nine', 'quality', 'side'):
                with self.subTest(commit=commit, name=name), self.assertRaisesRegex(AssertionError, 'Outside'):
                    self.verify(history=[(commit, name)])

    def test_login_template_only_after_delivery_boundary(self):
        name = 'medical_admin/static/login.html'
        self.assertEqual(runner.INTEGRATED_SOURCE - runner.QUALITY_SOURCE, {name})
        for entry in ('stage', 'work', 'new'):
            self.assertEqual(self.verify(after_icon=True, **{entry: [name]}), {name})
            with self.assertRaisesRegex(AssertionError, 'Outside'):
                self.verify(**{entry: [name]})
            with self.assertRaisesRegex(AssertionError, 'Outside'):
                self.verify(after_icon=True, **{entry: [name + '.copy']})
        self.assertEqual(self.verify(after_icon=True, history=[('latest', name)]), {name})
        for commit in ('nine', 'quality', 'after', 'icon', 'side'):
            with self.subTest(commit=commit), self.assertRaisesRegex(AssertionError, 'Outside'):
                self.verify(after_icon=True, history=[(commit, name)])

    def test_unknown_and_similar_names_rejected_in_all_states(self):
        for name in ('medical_admin/quality_extra.py', 'medical_admin/static/quality-new.js',
                     'medical_admin/临时.py', 'medical_admin/static/nested/quality.css'):
            for entry in ('stage', 'work', 'new'):
                with self.subTest(entry=entry, name=name), self.assertRaisesRegex(AssertionError, 'Outside'):
                    self.verify(**{entry: [name]})
            with self.assertRaisesRegex(AssertionError, 'Outside'):
                self.verify(history=[('after', name)])

    def test_old_and_side_branch_history_is_not_reauthorized(self):
        for commit in ('nine', 'quality', 'side'):
            with self.subTest(commit=commit), self.assertRaisesRegex(AssertionError, 'Outside'):
                self.verify(history=[(commit, 'medical_admin/quality.py')])
        for entry in ('stage', 'work', 'new'):
            with self.subTest(entry=entry), self.assertRaisesRegex(AssertionError, 'Outside'):
                self.verify(after_base=False, **{entry: QUALITY_FILES})
        self.assertEqual(self.verify(after_base=False, work=['medical_admin/technology.py']),
                         {'medical_admin/technology.py'})
