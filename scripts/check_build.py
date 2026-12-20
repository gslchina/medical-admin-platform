"""Run the existing protected backend suite with build-local dependencies."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def main():
    env = os.environ.copy()
    # Some test_*.py cases actually drive Chrome. Use the installed browser.
    if sys.platform in ('darwin', 'win32'):
        # Match resolved Git fixture paths even under /var or an 8.3 alias.
        env['TMPDIR'] = str(Path(tempfile.gettempdir()).resolve())
    if sys.platform == 'darwin':
        env.setdefault('CHROMIUM_PATH', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    elif sys.platform == 'win32':
        # Redirected Windows output must also handle Chinese diagnostics.
        env['PYTHONIOENCODING'] = 'utf-8'
        program_files = Path(os.environ.get('ProgramFiles', r'C:\Program Files'))
        env.setdefault('CHROMIUM_PATH', str(program_files / 'Google/Chrome/Application/chrome.exe'))
    if not Path(env.get('CHROMIUM_PATH', '')).is_file():
        raise SystemExit('Set CHROMIUM_PATH to the installed Chrome or Chromium executable.')
    if subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'baseline-before-overhaul^{commit}'],
                      cwd=ROOT, stdout=subprocess.DEVNULL).returncode:
        raise SystemExit('Build from a full checkout including the baseline-before-overhaul tag.')
    # Nested synthetic Git repositories must see the same checkout conversion.
    setting = subprocess.run(['git', 'config', '--get', 'core.autocrlf'], cwd=ROOT,
                             capture_output=True, text=True, encoding='utf-8', check=False)
    if setting.returncode == 0:
        index = int(env.get('GIT_CONFIG_COUNT', '0'))
        env[f'GIT_CONFIG_KEY_{index}'] = 'core.autocrlf'
        env[f'GIT_CONFIG_VALUE_{index}'] = setting.stdout.strip()
        env['GIT_CONFIG_COUNT'] = str(index + 1)
    elif setting.returncode != 1:
        raise SystemExit('Cannot read the Git checkout settings.')
    return subprocess.run([sys.executable, '-B', 'tools/run_phase0.py', '--suite', 'all',
                           '--part', 'backend', '--skip-screenshots'], cwd=ROOT, env=env).returncode


if __name__ == '__main__':
    raise SystemExit(main())
