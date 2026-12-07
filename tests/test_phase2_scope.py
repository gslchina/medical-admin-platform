import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import check_phase0
import run_phase0

class Phase2Scope(unittest.TestCase):
    def test_current_authorized_scope_and_hashes(self):
        result=run_phase0.phase1_protection()
        self.assertIn('medical_admin/static/contacts.js',result['allowedSourceFiles'])
        self.assertIn('medical_admin/static/style.css',result['allowedSourceFiles'])

    def test_outside_source_stays_rejected(self):
        original=check_phase0.git
        def git(*args):
            if args[:2]==('diff','baseline-before-overhaul..HEAD') and '--name-only' in args:
                return CompletedProcess(args,0,'medical_admin/db.py\n','')
            return original(*args)
        with patch.object(check_phase0,'git',git):
            with self.assertRaisesRegex(AssertionError,'Outside'):run_phase0.phase1_protection()

    def test_protection_and_registry_remain_frozen(self):
        for path in ['tools/check_phase0.py','docs/phase0/APPROVED_TEST_CHANGES.json']:
            with self.subTest(path=path):
                original=check_phase0.git
                def git(*args):
                    if args[0]=='diff' and '--name-only' in args and path in args:
                        return CompletedProcess(args,0,path+'\n','')
                    return original(*args)
                with patch.object(check_phase0,'git',git):
                    with self.assertRaisesRegex(AssertionError,'Frozen'):run_phase0.phase1_protection()
