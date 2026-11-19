"""Test-only bootstrap for the legacy smoke subprocess, always explicit temp data."""
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'tools')]
from run_phase0 import install_guard
from phase0_support import offset_clock
from medical_admin.server import main

if __name__=='__main__':
    if '--data-dir' not in sys.argv:raise RuntimeError('Explicit synthetic data directory required')
    folder=Path(sys.argv[sys.argv.index('--data-dir')+1]).resolve()
    sandbox=Path(os.environ['TEMP']).resolve()
    if not folder.is_relative_to(sandbox):raise RuntimeError('Server data must be under the test sandbox')
    install_guard(sandbox)
    with offset_clock():main()
