"""Check the Windows build child without changing the caller or the test gate."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_build


class WindowsBuildEnvironment(unittest.TestCase):
    def test_resolved_temp_and_unicode_output_only_in_test_process(self):
        with tempfile.TemporaryDirectory() as folder:
            physical = Path(folder) / '实际 目录'
            child = physical / 'child'
            child.mkdir(parents=True)
            alias = str(child / '..')
            values = {'CHROMIUM_PATH': sys.executable, 'TMPDIR': alias, 'PYTHONIOENCODING': 'cp1252'}
            git = subprocess.CompletedProcess([], 0, stdout='true\n')
            with patch.dict(os.environ, values), patch.object(sys, 'platform', 'win32'), \
                    patch.object(tempfile, 'tempdir', alias), \
                    patch.object(subprocess, 'run', return_value=git) as run:
                self.assertEqual(check_build.main(), 0)
                self.assertEqual(os.environ['TMPDIR'], alias)
                self.assertEqual(os.environ['PYTHONIOENCODING'], 'cp1252')
            env = run.call_args.kwargs['env']
            self.assertEqual(env['TMPDIR'], str(physical.resolve()))
            self.assertEqual(env['PYTHONIOENCODING'], 'utf-8')
            self.assertEqual(run.call_args.args[0], [sys.executable, '-B', 'tools/run_phase0.py',
                             '--suite', 'all', '--part', 'backend', '--skip-screenshots'])
