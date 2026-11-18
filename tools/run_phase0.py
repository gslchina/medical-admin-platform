"""Offline Phase 0 entry point. Never uses an existing application data directory."""
from __future__ import annotations
import argparse
import importlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'tools/.cache/phase0'
sys.path[:0] = [str(ROOT), str(ROOT/'tests'), str(ROOT/'tools')]

def install_guard(folder):
    """CPython audit hook blocks SQLite and private-file access outside sandbox."""
    allowed = Path(folder).resolve()
    def audit(event, args):
        if event not in ('open', 'sqlite3.connect') or not args:
            return
        raw = args[0]
        if isinstance(raw, int) or raw in (':memory:', ''):
            return
        if not isinstance(raw, (str, bytes, os.PathLike)):
            return
        raw = os.fsdecode(raw)
        if event == 'sqlite3.connect' and raw.startswith('file:'):
            raw = urllib.request.url2pathname(urllib.parse.unquote(urllib.parse.urlsplit(raw).path))
        path = Path(raw).resolve()
        sensitive = (event == 'sqlite3.connect' or path.name == 'auth.json'
                     or '.sqlite3' in path.name or path.suffix == '.db' or 'backups' in path.parts
                     or (path.is_relative_to(ROOT) and 'data' in path.relative_to(ROOT).parts))
        if sensitive and not path.is_relative_to(allowed):
            raise RuntimeError('Phase0 safety guard: private path outside temporary sandbox')
    sys.addaudithook(audit)

def collect(pattern):
    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    seen = set()
    for file in sorted((ROOT/'tests').glob(pattern)):
        if file.name == 'browser_smoke.py':
            continue  # executable script, run once separately
        module = importlib.import_module(file.stem)
        for obj in vars(module).values():
            if (isinstance(obj, type) and issubclass(obj, unittest.TestCase)
                    and obj.__module__ == module.__name__):
                for test in loader.loadTestsFromTestCase(obj):
                    if test.id() not in seen:
                        seen.add(test.id()); suite.addTest(test)
    return suite

class TrackingResult(unittest.TextTestResult):
    diagnostics = None
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.executed = set()
    def startTest(self, test):
        self.executed.add(test.id())
        super().startTest(test)
    def addError(self, test, err):
        super().addError(test, err)
        if self.diagnostics: self.diagnostics.capture(test, err, 'error')
    def addFailure(self, test, err):
        super().addFailure(test, err)
        if self.diagnostics: self.diagnostics.capture(test, err, 'failure')

def classify(results, registry, full_run):
    known = registry['knownFailures']
    expected = registry['expectedFailures']
    registered = set(known) | set(expected)
    rows = [v for v in results.values() if isinstance(v, dict)]
    failures = {t for v in rows for t, _ in v.get('failures', [])}
    errors = {t for v in rows for t, _ in v.get('errors', [])}
    expected_failed = {t for v in rows for t in v.get('expectedFailures', [])}
    unexpected = {t for v in rows for t in v.get('unexpectedSuccesses', [])}
    executed = {t for v in rows for t in v.get('executed', [])}
    skipped = {t for v in rows for t, _ in v.get('skipped', [])}
    missing = (registered - executed) | (registered & skipped) if full_run else set()
    unexpected.update((registered & executed) - failures - errors - expected_failed - skipped)
    unregistered = (failures - set(known)) | errors | (expected_failed - set(expected))
    classification = dict(knownFailures={t: known[t] for t in sorted(failures & set(known))},
        expectedFailures=sorted(expected_failed & set(expected)),
        unregisteredFailures=sorted(unregistered), unexpectedSuccesses=sorted(unexpected),
        missingRegisteredTests=sorted(missing))
    exit_code = int(bool(unregistered or unexpected or missing) or any(
        v.get('exitCode', 0) or v.get('pageErrors') or v.get('blocked') for v in rows))
    return classification, exit_code


B03_FIRST = '39f11061bc1dd710327463529add9732b160422c'
B03_HANDOFF = '7dad6b777445de0aa615119b26198986f310495b'
B03_BASE = '955102a8b74ee487dea902f98980b5e09b899d70'
B03_BLOCK_SHA256 = '28bb2d63489312eae7e6a7ebc0c4db92335ec7fc026c7612d1c07569b53c4a94'
B03_HISTORY_BLOBS = {
    'tests/browser_contacts_v2.py': 'd1f5b2bdfafc08f09da207f70dad1c5a8172fbae',
    'tests/test_css_colors.py': '46d21e222586b2cbc2d47e639d8c02708661ce2a',
    'tests/test_phase2_package.py': '9b1d183b832ffbe2c4abb8237f0315a790f43a3b',
    'tests/test_phase2_scope.py': 'd4ab9dfc82e2c2f86945b2f18c7548702f02538e',
}


APPROVED_TEST_REGISTRY = 'docs/phase0/APPROVED_TEST_CHANGES.json'
LAYOUT_HANDOFF = 'ddc3b77c39f5158c6668a3f463c35eb79da5b18a'
LAYOUT_BASE = '77bcc280c7bead389d38acb2cd7a2d203e05773a'
LAYOUT_HISTORY_BLOBS = {
    ('M', 'tests/phase0_known_differences.json'): '7c8d551d7aa68ec1a6a9ba578ef06616299cb18b',
    ('A', 'tests/test_b03_protection.py'): 'f63f2dd7b7e4d98b8c7da6a45eebd9cb2057ba4b',
}
LAYOUT_BLOCKS = {
    'tests/browser_dashboard_headers.py': (70, '043cc72b4802309d1a07fbcefe8ac42f8f1e2cbdc77a89fca2884f90d831d643'),
    'tests/browser_workflow.py': (142, '3bb87fe84d63aad8c4b9ff539be6315f314213a976bf1060043fe9f0ebfb1644'),
}


def git_bytes(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.PIPE)


def blob(ref, path):
    return git_bytes('cat-file', 'blob', ref + ':' + path)


def require_ancestor(older, newer):
    try:
        git_bytes('merge-base', '--is-ancestor', older, newer)
    except subprocess.CalledProcessError as error:
        raise AssertionError(f'Missing base or invalid ancestor chain: {older} -> {newer}') from error


def changed_tests(older, newer):
    return git_bytes('diff', '--no-renames', '--name-status', older, newer, '--', 'tests/').decode('utf-8').splitlines()


def verify_b03_history():
    import hashlib
    registry = APPROVED_TEST_REGISTRY
    workflow = 'tests/browser_workflow.py'

    for older, newer in ((B03_FIRST, B03_HANDOFF), (B03_HANDOFF, B03_BASE), (B03_BASE, 'HEAD')):
        require_ancestor(older, newer)

    changes = git_bytes('diff', '--no-renames', '--name-status', B03_FIRST, B03_HANDOFF, '--', 'tests/').decode('utf-8').splitlines()
    if sorted(changes) != sorted('A\t' + path for path in B03_HISTORY_BLOBS):
        raise AssertionError('Expected exactly four additions in historical tests: ' + repr(changes))
    for path, expected in B03_HISTORY_BLOBS.items():
        if git_bytes('rev-parse', B03_HANDOFF + ':' + path).decode('ascii').strip() != expected:
            raise AssertionError('Unexpected historical blob: ' + path)

    for path in (workflow, registry):
        for ref in (B03_FIRST, B03_HANDOFF, B03_BASE):
            if not git_bytes('ls-tree', ref, '--', path).startswith(b'100644 blob '):
                raise AssertionError('Invalid B03 file mode: ' + path)
    if git_bytes('diff', '--name-status', B03_HANDOFF, B03_BASE, '--', 'tests/').decode('utf-8').splitlines() != ['M\t' + workflow]:
        raise AssertionError('Changed test paths outside B03')
    before = blob(B03_HANDOFF, workflow).splitlines(keepends=True)
    after = blob(B03_BASE, workflow)
    prefix, suffix = b''.join(before[:191]), b''.join(before[194:])
    if not suffix or not after.startswith(prefix) or not after.endswith(b'\n' + suffix):
        raise AssertionError('Changed test bytes outside B03')
    if hashlib.sha256(after[len(prefix):-len(suffix)]).hexdigest() != B03_BLOCK_SHA256:
        raise AssertionError('Unreviewed B03 assertion bytes')

    original, updated = blob(B03_FIRST, registry), blob(B03_BASE, registry)
    entries = json.loads(original.decode('utf-8'))['files']
    old_hash, = [entry['sha256'].encode('ascii') for entry in entries if entry['path'] == workflow]
    new_hash = hashlib.sha256(after.replace(b'\n', b'\r\n')).hexdigest().encode('ascii')
    if old_hash == new_hash or original.count(old_hash) != 1 or original.replace(old_hash, new_hash) != updated:
        raise AssertionError('Expected only the B03 raw-byte SHA-256 in the approval registry to change')


def freeze_approved_tests(base, oldtests, byte_locked):
    frozen = sorted({APPROVED_TEST_REGISTRY, *oldtests, *byte_locked})
    if (git_bytes('log', '--full-history', '--format=%H', base + '..HEAD', '--', *frozen)
            or git_bytes('diff', '--name-only', base, '--', *frozen)
            or git_bytes('diff', '--cached', '--name-only', base, '--', *frozen)):
        raise AssertionError('Frozen registry or locked test changed after ' + base)
    for path in (APPROVED_TEST_REGISTRY, *byte_locked):
        target = ROOT / path
        expected = blob(base, path).replace(b'\n', b'\r\n')
        if target.is_symlink() or not target.is_file() or target.read_bytes() != expected:
            raise AssertionError('Frozen raw working-tree bytes changed: ' + path)


def verify_b03_protection(oldtests):
    verify_b03_history()
    freeze_approved_tests(B03_BASE, oldtests, ('tests/browser_workflow.py', *B03_HISTORY_BLOBS))


def verify_layout_protection(oldtests):
    import hashlib
    for older, newer in ((B03_BASE, LAYOUT_HANDOFF), (LAYOUT_HANDOFF, LAYOUT_BASE), (LAYOUT_BASE, 'HEAD')):
        require_ancestor(older, newer)

    history = changed_tests(B03_BASE, LAYOUT_HANDOFF)
    if sorted(history) != sorted(f'{status}\t{path}' for status, path in LAYOUT_HISTORY_BLOBS):
        raise AssertionError('Unexpected tests in the approved layout history: ' + repr(history))
    for (_, path), digest in LAYOUT_HISTORY_BLOBS.items():
        expected = f'100644 blob {digest}\t{path}'
        if git_bytes('ls-tree', LAYOUT_HANDOFF, '--', path).decode('utf-8').strip() != expected:
            raise AssertionError('Unexpected layout historical blob or mode: ' + path)

    registry = APPROVED_TEST_REGISTRY
    original = blob(B03_BASE, registry)
    if blob(LAYOUT_HANDOFF, registry) != original:
        raise AssertionError('Changed approval registry before the approved layout assertion commit')
    if sorted(changed_tests(LAYOUT_HANDOFF, LAYOUT_BASE)) != sorted('M\t' + path for path in LAYOUT_BLOCKS):
        raise AssertionError('Changed tests outside the approved layout paths')
    entries = {entry['path']: entry['sha256'] for entry in json.loads(original.decode('utf-8'))['files']}
    updated = original
    for path, (line, digest) in LAYOUT_BLOCKS.items():
        for ref in (LAYOUT_HANDOFF, LAYOUT_BASE):
            if not git_bytes('ls-tree', ref, '--', path).startswith(b'100644 blob '):
                raise AssertionError('Invalid layout test file mode: ' + path)
        before = blob(LAYOUT_HANDOFF, path).splitlines(keepends=True)
        after = blob(LAYOUT_BASE, path)
        prefix, suffix = b''.join(before[:line-1]), b''.join(before[line:])
        if not suffix or not after.startswith(prefix) or not after.endswith(b'\n' + suffix):
            raise AssertionError('Changed bytes outside the approved layout assertion: ' + path)
        if hashlib.sha256(after[len(prefix):-len(suffix)]).hexdigest() != digest:
            raise AssertionError('Unreviewed layout assertion bytes: ' + path)
        old_hash = entries[path].encode('ascii')
        new_hash = hashlib.sha256(after.replace(b'\n', b'\r\n')).hexdigest().encode('ascii')
        if old_hash == new_hash or updated.count(old_hash) != 1:
            raise AssertionError('Invalid layout approval registry hash change: ' + path)
        updated = updated.replace(old_hash, new_hash)
    if (blob(LAYOUT_BASE, registry) != updated
            or not git_bytes('ls-tree', LAYOUT_BASE, '--', registry).startswith(b'100644 blob ')):
        raise AssertionError('Expected only the reviewed SHA-256 fields in the approval registry to change')
    freeze_approved_tests(LAYOUT_BASE, oldtests, (*LAYOUT_BLOCKS, *B03_HISTORY_BLOBS))


def phase1_protection():
    """Explicit Phase 1A/2 source scope; original Phase 0 check stays frozen."""
    import hashlib
    from check_phase0 import git, approved_test_changes
    allowed = {'medical_admin/server.py', 'medical_admin/attachments.py', 'medical_admin/static/app.js', 'medical_admin/static/office.js',
        'medical_admin/static/style.css', 'medical_admin/static/index.html',
        'medical_admin/static/contacts.js', 'medical_admin/static/contacts.css',
        'medical_admin/static/styleguide.html', 'medical_admin/static/styleguide.js',
        'medical_admin/static/styleguide.css'}
    scopes = [('baseline-before-overhaul..HEAD',), (), ('--cached',)]
    changed = set()
    for scope in scopes:
        changed.update(git('diff', *scope, '--name-only', '--', 'medical_admin/').stdout.splitlines())
    if changed - allowed:
        raise AssertionError('Outside approved phase1A/phase2 source scope: '+str(sorted(changed-allowed)))
    for base, path in [('6aef540', 'tools/check_phase0.py'),
                       (LAYOUT_BASE, APPROVED_TEST_REGISTRY)]:
        if (git('diff',base,'--name-only','--',path).stdout.strip()
                or git('diff','--cached','--name-only','HEAD','--',path).stdout.strip()):
            raise AssertionError('Frozen protection tool/approval registry changed: '+path)
    private = ['data/medical.sqlite3','medical.sqlite3','medical.sqlite3-wal','medical.sqlite3-shm',
        'backups/placeholder.txt','nested/backups/placeholder.txt','auth.json','.env.local','sample.log']
    public = ['docs/phase0/screenshots/overview-1920.png','docs/phase0/screenshots/manifest.json',
        'tools/run_phase0.py','tools/make_fixture_db.py']
    checks = {}
    for path in private+public:
        result=git('check-ignore','-v','--no-index','--',path)
        if (result.returncode == 0) != (path in private):
            raise AssertionError('Unexpected ignore rule: '+path)
        checks[path] = result.stdout.strip()
    for name in git('ls-files','-z').stdout.split('\0'):
        if not name: continue
        path=Path(name)
        if (path.name=='auth.json' or '.sqlite3' in path.name or path.suffix in ('.db','.sqlite')
            or 'backups' in path.parts or path.parts[0]=='data'):
            raise AssertionError('Private data tracked: '+name)
    oldtests=git('ls-tree','-r','--name-only','baseline-before-overhaul','tests/').stdout.splitlines()
    verify_b03_history()
    verify_layout_protection(oldtests)
    approved, tests_changed = approved_test_changes(oldtests)
    output=ROOT/'docs/phase0/screenshots'
    manifest=json.loads((output/'manifest.json').read_text(encoding='utf-8'))
    assert manifest['timezone']=='+08:00' and len(manifest['files'])==40
    for width in (1920,1440,1280,1024):
        assert sum(x['viewport']['width']==width for x in manifest['files'])==10
    for item in manifest['files']:
        assert item['timezone']=='+08:00' and item['dateOffsetMinutes']==-480
        if item['retained']:
            raw=(output/item['file']).read_bytes()
            assert len(raw)==item['bytes'] and hashlib.sha256(raw).hexdigest()==item['sha256']
    return dict(mode='phase1A-phase2-approved-source-scope',allowedSourceFiles=sorted(allowed),
        changedSourceFiles=sorted(changed), businessDiff=git('diff','--stat','baseline-before-overhaul..HEAD','--','medical_admin/').stdout,
        approvedTestChanges=approved,changedExistingTests=tests_changed,ignoreChecks=checks,
        trackedPrivatePaths=[],screenshots=40,timezone='+08:00')


def main():
    global REPORT
    parser = argparse.ArgumentParser()
    parser.add_argument('--suite', choices=['existing','golden','all'], default='all')
    parser.add_argument('--skip-screenshots', action='store_true')
    parser.add_argument('--smoke-only', action='store_true')
    parser.add_argument('--part', choices=['all','backend','browser'], default='all')
    parser.add_argument('--match', help='Optional test ID substring for focused verification')
    parser.add_argument('--update-baseline', action='store_true', help='Explicitly replace committed phase0 outputs')
    args = parser.parse_args()
    REPORT = ROOT / ('docs/phase0' if args.update_baseline else 'tools/.cache/phase0')
    REPORT.mkdir(parents=True, exist_ok=True)
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    os.environ['TZ'] = 'Asia/Shanghai'
    os.environ.setdefault('CHROMIUM_PATH', r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    from phase0_diagnostics import Diagnostics
    registry=json.loads((ROOT/'tests/phase0_known_differences.json').read_text(encoding='utf-8'))
    from csp_audit import CSPAudit
    csp_audit = CSPAudit()
    diagnostics = Diagnostics(registry)
    TrackingResult.diagnostics = diagnostics
    results = {}
    with tempfile.TemporaryDirectory(prefix='medical-phase0-') as sandbox:
        os.environ['TMP'] = os.environ['TEMP'] = sandbox
        tempfile.tempdir = sandbox
        install_guard(sandbox)
        from playwright.sync_api import Browser, Page, Locator
        original_context = Browser.new_context
        def context(browser, *a, **kw):
            kw['timezone_id'] = 'Asia/Shanghai'
            return csp_audit.attach(original_context(browser, *a, **kw))
        def screenshot_wrapper(original):
            def screenshot(obj, *a, **kw):
                if kw.get('path'):
                    kw['path'] = str(Path(sandbox)/Path(kw['path']).name)
                return original(obj, *a, **kw)
            return screenshot
        with diagnostics.timing(), patch.object(Browser, 'new_context', context), \
             patch.object(Page, 'screenshot', screenshot_wrapper(Page.screenshot)), \
             patch.object(Locator, 'screenshot', screenshot_wrapper(Locator.screenshot)):
            if args.smoke_only:
                import medical_admin.server
                from phase0_support import offset_clock
                original_popen=subprocess.Popen
                def spawn(command,*a,**kw):
                    if isinstance(command,list) and command[1:3]==['-m','medical_admin.server']:
                        command=[command[0],'-B',str(ROOT/'tools/phase0_server.py')]+command[3:]
                    return original_popen(command,*a,**kw)
                with offset_clock(),patch.object(subprocess,'Popen',spawn):
                    runpy.run_path(str(ROOT/'tests/browser_smoke.py'), run_name='__main__')
                return 0
            patterns = []
            if args.suite in ('existing','all'):
                patterns += ['test_*.py','browser*.py']
            else:
                patterns += ['test_phase0*.py','browser_phase0*.py']
            if args.part != 'all':
                patterns = [p for p in patterns if p.startswith('test_') == (args.part == 'backend')]
            for pattern in patterns:
                suite = collect(pattern)
                if args.suite == 'existing':
                    suite = unittest.TestSuite(t for t in suite if 'phase0' not in t.__class__.__module__)
                if args.match:
                    suite = unittest.TestSuite(t for t in suite if args.match in t.id())
                with (REPORT/(pattern.replace('*','all')+'.log')).open('w', encoding='utf-8') as log:
                    from phase0_support import offset_clock
                    with offset_clock():
                        result = unittest.TextTestRunner(stream=log, verbosity=2, resultclass=TrackingResult).run(suite)
                results[pattern] = dict(tests=result.testsRun, executed=sorted(result.executed), failures=[(t.id(),s) for t,s in result.failures],
                    errors=[(t.id(),s) for t,s in result.errors],
                    expectedFailures=[t.id() for t,s in result.expectedFailures],
                    unexpectedSuccesses=[t.id() for t in result.unexpectedSuccesses],
                    skipped=[(t.id(),s) for t,s in result.skipped])
                passed=result.testsRun-len(result.failures)-len(result.errors)-len(result.expectedFailures)-len(result.unexpectedSuccesses)-len(result.skipped)
                print(pattern, 'tests', result.testsRun, 'passed', passed, 'failures', len(result.failures),
                      'errors', len(result.errors), 'knownExpected', len(result.expectedFailures),
                      'unexpectedSuccesses',len(result.unexpectedSuccesses), flush=True)
            with offset_clock():
                diagnostics.finish(REPORT)
            if args.suite in ('existing','all') and args.part == 'all':
                for name, command in [('node',['node','--test','tests/search.test.js']),
                                      ('smoke',[sys.executable,'-B',__file__,'--smoke-only'])]:
                    proc = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
                    (REPORT/(name+'.log')).write_text(proc.stdout+proc.stderr, encoding='utf-8')
                    results[name] = dict(exitCode=proc.returncode)
                    print(name, proc.returncode, flush=True)
        if args.suite == 'all' and not args.skip_screenshots:
            if not (ROOT/'tools/capture_phase0.py').exists():
                results['screenshots'] = dict(blocked='T5 not implemented yet')
            else:
                from capture_phase0 import capture
                results['screenshots'] = capture(Path(sandbox)/'visual', output=REPORT/'screenshots')
        if args.suite == 'all' and args.part == 'all':
            from check_phase0 import check
            results['protection'] = phase1_protection()
        results['csp'] = csp_audit.write(REPORT)
    results['timezone'] = '+08:00'
    results['clockPolicy'] = 'legacy real clock; golden and visual fixed 2026-11-16T12:00:00+08:00'
    registry=json.loads((ROOT/'tests/phase0_known_differences.json').read_text(encoding='utf-8'))
    classification, exit_code = classify(results, registry,
        args.suite == 'all' and args.part == 'all' and not args.match)
    results['classification'] = classification
    print('SUMMARY failures:',len(classification['unregisteredFailures']),
          'known differences:',len(classification['knownFailures'])+len(classification['expectedFailures']),
          'unexpected successes:',len(classification['unexpectedSuccesses']),
          'missing registered tests:',len(classification['missingRegisteredTests']),flush=True)
    if classification['unexpectedSuccesses']:
        print('意外通过，需复核:', ', '.join(classification['unexpectedSuccesses']),flush=True)
    if classification['missingRegisteredTests']:
        print('核验缺失:', ', '.join(classification['missingRegisteredTests']),flush=True)
    suffix = '' if args.part == 'all' else '-'+args.part
    if args.match:suffix+='-matched'
    (REPORT/('RESULTS-'+args.suite+suffix+'.json')).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
