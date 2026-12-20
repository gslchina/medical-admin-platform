"""Mac build preflight must use a physical temporary root in its child only."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_build


class MacBuildEnvironment(unittest.TestCase):
    def test_resolves_sandbox_root_without_changing_parent_or_test_command(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            physical = root / '实际 目录'
            physical.mkdir()
            if sys.platform == 'darwin':
                alias = root / 'alias'
                alias.symlink_to(physical, target_is_directory=True)
            else:
                # Other platforms may restrict symlink creation.
                child = physical / 'child'
                child.mkdir()
                alias = child / '..'
            values = {'CHROMIUM_PATH': sys.executable, 'TMPDIR': str(alias)}
            git = subprocess.CompletedProcess([], 0, stdout='true\n')
            with patch.dict(os.environ, values), patch.object(sys, 'platform', 'darwin'), \
                    patch.object(tempfile, 'tempdir', str(alias)), \
                    patch.object(subprocess, 'run', return_value=git) as run:
                self.assertEqual(check_build.main(), 0)
                self.assertEqual(os.environ['TMPDIR'], str(alias))
            command = run.call_args.args[0]
            self.assertEqual(command, [sys.executable, '-B', 'tools/run_phase0.py', '--suite',
                                       'all', '--part', 'backend', '--skip-screenshots'])
            self.assertEqual(run.call_args.kwargs['env']['TMPDIR'], str(physical.resolve()))
