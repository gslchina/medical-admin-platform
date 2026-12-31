"""Offline Phase 0 entry point. Never uses an existing application data directory."""
from __future__ import annotations
from contextlib import ExitStack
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
WORKFLOW_TEST = 'tests/browser_workflow.py'
DASHBOARD_HEADERS_TEST = 'tests/browser_dashboard_headers.py'
WORKFLOW_COMPATIBILITY_COMMIT = 'aa2a4215c4f14de4721ef2c57f3e7f81d0a502af'
WORKFLOW_COMPATIBILITY_SHA256 = '8f0b55a5da6e40ba984c8c4ed56ef11d25bf6b4e375c068189f28688933ec54e'
OVERVIEW_PALETTE_COMMIT = '93fd7367d98c25ddd15e93eb98dbb4920403e48c'
OVERVIEW_PALETTE_REGISTRY_SHA256 = '60a84cf5d862c1bcf4a94a8a4f813432b6e1641dc9495671670185c3de11ba94'
OVERVIEW_RING_REGISTRY_SHA256 = '35447b23ab9ab3e467400d379802086f9c7d0b3c475f55207f23aa6418082b8b'

OVERVIEW_RING_COMMIT = '2f7a6d4dc13f2051ec9121ec1ac535fc903767c0'
A3_REVIEW_BASE = 'fd2455e5fc2b39e8cdb8a1d7af835a4d41db7bb7'
A3_REGISTRY_SHA256 = '70ef6647e9b9fe28ac127bfde849316c2b63597b0f4d43c3d295982b848481d7'
A3_IDLE_TEST = 'tests/browser_1b_idle_session.py'
A3_TESTS = (
    WORKFLOW_TEST, DASHBOARD_HEADERS_TEST, 'tests/browser_summary_cards.py',
    'tests/browser_search.py', 'tests/browser_smoke.py', A3_IDLE_TEST,
)

NINE_COMMIT = 'baa66afb21e4d8935457c74f8b1a6e9ddb68211c'
TEN_COMMIT = '8ebe6afa339f7478b68295dbe150f61c260a11d9'
ELEVEN_REGISTRY_SHA256 = '13a685a8db8c9ffe2477754ff345957592eb30ca242a30830fb1c864c338e5bf'
TEN_REGISTRY_SHA256 = 'f22661102ef89819ca5a3d4f14f91753675954d5985ab03ab290b24fe0ed2d26'
TEN_TESTS = (WORKFLOW_TEST, 'tests/browser_phase0_formulas.py', 'tests/phase0_known_differences.json')
OFFICE_TEST_APPROVALS = {
    'tests/browser_office.py': (
        'ecd3beb849fea9a8f7a5cc4957a392b9d71b4bd6d860f95dcda5e214e7d36a9a',
        (
            'aa2a4215c4f14de4721ef2c57f3e7f81d0a502af',
        ),
    ),
    'tests/browser_1c_office_selectors.py': (
        '36c817017ccca95ea33cf64bde9906ec48cd1d12b4238182813455227c5de4c9',
        (
            'aa2a4215c4f14de4721ef2c57f3e7f81d0a502af',
            'e2ccb17f9299a1254fb4eb6054c2cbca01de8d3b',
        ),
    ),
    'tests/browser_phase0_formulas.py': (
        '5cb32d32c3a694371c439af1a559a5d7d51b7db5e89556b4e8828d1bf94e66b4',
        (
            'aa2a4215c4f14de4721ef2c57f3e7f81d0a502af',
            '3499b30a95e6b49ef9590da5594ee22cef4f7c37',
            'f1abed91546ca2a34a13b030311c68a20abe6d66',
        ),
    ),
    'tests/browser_1b_idle_session.py': (
        'df6a0c71f407ead9cceb23b9b7dbb691b4c512a6f5f2ab89764c95d0a6e61cac',
        (
            '39ff3f2402c5175a3140a07f4f19c312c3752470',
            'd344e5eca2ab3e49deb675355822e28612820bc2',
        ),
    ),
    'tests/browser_csp_tour.py': (
        'dbe5d62b034cf3ecf8a0eeda740160686a2a91e53115a7968af44d11bb9cd648',
        (),
    ),
    'tests/phase0_known_differences.json': (
        '6c2dbbbd22090382f26d3ea8e4e05007c842be3e629d3329a9f5d7fa69f65014',
        (
            '3499b30a95e6b49ef9590da5594ee22cef4f7c37',
            'f1abed91546ca2a34a13b030311c68a20abe6d66',
        ),
    ),
    'tests/browser_attachments.py': (
        '1b71de32ff4be585c3a0d77352acd9fb0000191c6cccb1124f1cf1c94f279e3f',
        (),
    ),
    'tests/test_attachments.py': (
        'e60821a3763697d7349bdb7d8d590e7c5dbd8ef50126c2276e583a80752e9358',
        (),
    ),
    'tests/test_office.py': (
        '782234c7b6706d6ec6cae3a98e243c5782f17e589fc5b3c4038bbbd291274b18',
        (),
    ),
}


def git_blob(ref, path):
    return subprocess.check_output(['git', 'cat-file', 'blob', f'{ref}:{path}'],
                                   cwd=ROOT, stderr=subprocess.PIPE)


def verify_reviewed_test_update(git, path, base, digest, *, prior_history=()):
    """Lock one reviewed transition without losing the earlier path history."""
    import hashlib

    history = git('log', '--full-history', '--format=%H', base + '..HEAD', '--', path).stdout.splitlines()
    if len(history) != len(prior_history) + 1 or tuple(history[1:]) != prior_history:
        raise AssertionError('Frozen test update history differs from the reviewed transition: ' + path)
    updated = history[0]
    parents = git('rev-list', '--parents', '-n', '1', updated).stdout.split()
    if len(parents) != 2 or git('merge-base', base, updated).stdout.strip() != base:
        raise AssertionError('Frozen test update history has an invalid ancestor: ' + path)
    if (git('diff', '--name-only', 'HEAD', '--', path).stdout.strip()
            or git('diff', '--cached', '--name-only', 'HEAD', '--', path).stdout.strip()):
        raise AssertionError('Frozen reviewed test bytes changed in index or working tree: ' + path)
    if not git('ls-tree', 'HEAD', '--', path).stdout.startswith('100644 blob '):
        raise AssertionError('Frozen reviewed test file mode changed: ' + path)
    approved_blob = git_blob(updated, path)
    if git_blob('HEAD', path) != approved_blob or git_blob('', path) != approved_blob:
        raise AssertionError('Frozen reviewed test bytes changed in committed content or index: ' + path)
    approved_bytes = approved_blob.replace(b'\n', b'\r\n')
    if hashlib.sha256(approved_bytes).hexdigest() != digest:
        raise AssertionError('Reviewed test SHA-256 mismatch: ' + path)
    target = ROOT / path
    if (target.is_symlink() or not target.resolve().is_relative_to(ROOT) or not target.is_file()
            or target.read_bytes() != approved_bytes):
        raise AssertionError('Frozen raw working-tree bytes changed: ' + path)
    return updated


VISUAL_BASE = 'e05db8405ef773f0ab99229dbd3f8cacfc216a90'
VISUAL_REGISTRY_SHA256 = '7039c48acf0037bbb7c8a576b351a8d0855132294d58cccaf74273f1720687f2'
VISUAL_TESTS = (
    'tests/browser_attachments.py', 'tests/browser_contacts_v2.py',
    DASHBOARD_HEADERS_TEST, 'tests/browser_office.py',
)


def verify_prior_update(git, path, base, digest, *, prior_history=()):
    """Prove the original approval through the parent of the visual transition."""
    import hashlib

    if path not in (*VISUAL_TESTS, APPROVED_TEST_REGISTRY):
        return verify_reviewed_test_update(git, path, base, digest, prior_history=prior_history)
    history = git('log', '--full-history', '--format=%H', base + '..' + VISUAL_BASE, '--', path).stdout.splitlines()
    if not history or tuple(history[1:]) != prior_history:
        raise AssertionError('Frozen pre-visual history changed: ' + path)
    old = history[0]
    raw = git_blob(old, path)
    if (len(git('rev-list', '--parents', '-n', '1', old).stdout.split()) != 2
            or git('merge-base', base, old).stdout.strip() != base
            or not git('ls-tree', VISUAL_BASE, '--', path).stdout.startswith('100644 blob ')
            or git_blob(VISUAL_BASE, path) != raw
            or hashlib.sha256(raw.replace(b'\n', b'\r\n')).hexdigest() != digest):
        raise AssertionError('Frozen pre-visual approval changed: ' + path)
    return old


def verify_visual_review(git):
    """Require the exact six files in one commit and freeze all subsequent bytes."""
    import hashlib

    registry = APPROVED_TEST_REGISTRY
    revision = verify_reviewed_test_update(git, registry, VISUAL_BASE, VISUAL_REGISTRY_SHA256)
    files = git('diff', '--no-renames', '--name-only', VISUAL_BASE, revision).stdout.splitlines()
    if (git('rev-parse', revision + '^').stdout.strip() != VISUAL_BASE
            or set(files) != {registry, 'tools/run_phase0.py', *VISUAL_TESTS}):
        raise AssertionError('Frozen visual approval is not atomic')
    record = json.loads(git_blob(revision, registry))
    transitions = record.pop('visualTransitions')
    if (record != json.loads(git_blob(VISUAL_BASE, registry))
            or [row['path'] for row in transitions] != list(VISUAL_TESTS)):
        raise AssertionError('Frozen visual registry differs')
    contact = 'tests/browser_contacts_v2.py'
    if (git('log', '--full-history', '--format=%H', B03_BASE + '..' + VISUAL_BASE, '--', contact).stdout.strip()
            or git_blob(VISUAL_BASE, contact) != git_blob(B03_BASE, contact)
            or not git('ls-tree', VISUAL_BASE, '--', contact).stdout.startswith('100644 blob ')):
        raise AssertionError('Frozen contact history differs')
    approved = {}
    for row in transitions:
        path = row['path']
        before = git_blob(VISUAL_BASE, path).replace(b'\n', b'\r\n')
        if (hashlib.sha256(before).hexdigest() != row['oldSha256']
                or row['oldSha256'] == row['newSha256']
                or verify_reviewed_test_update(git, path, VISUAL_BASE, row['newSha256']) != revision):
            raise AssertionError('Frozen visual transition differs: ' + path)
        approved[path] = row['newSha256']
    return approved


def verify_cockpit_compatibility(git, oldtests):
    import hashlib

    original = git_blob(B03_BASE, WORKFLOW_TEST)
    previous = WORKFLOW_COMPATIBILITY_COMMIT
    parents = git('rev-list', '--parents', '-n', '1', previous).stdout.split()
    if len(parents) != 2 or git('merge-base', B03_BASE, previous).stdout.strip() != B03_BASE:
        raise AssertionError('Invalid cockpit compatibility ancestry')
    compatible = git_blob(previous, WORKFLOW_TEST)
    if hashlib.sha256(compatible.replace(b'\n', b'\r\n')).hexdigest() != WORKFLOW_COMPATIBILITY_SHA256:
        raise AssertionError('Historical cockpit compatibility SHA-256 mismatch')
    revised = compatible.splitlines(keepends=True)
    original_lines = original.splitlines(keepends=True)
    if revised[:47] != original_lines[:47] or revised[48:] != original_lines[48:]:
        raise AssertionError('Reviewed cockpit compatibility change extends outside line 48')

    registry = git_blob(B03_BASE, APPROVED_TEST_REGISTRY)
    original_sha = hashlib.sha256(original.replace(b'\n', b'\r\n')).hexdigest().encode('ascii')
    if registry.count(original_sha) != 1:
        raise AssertionError('Frozen test approval registry has no unique workflow SHA-256')
    expected_registry = registry.replace(original_sha, WORKFLOW_COMPATIBILITY_SHA256.encode('ascii'))
    if git_blob(previous, APPROVED_TEST_REGISTRY) != expected_registry:
        raise AssertionError('Historical cockpit approval registry differs')

    palette = git_blob(OVERVIEW_PALETTE_COMMIT, APPROVED_TEST_REGISTRY)
    if hashlib.sha256(palette.replace(b'\n', b'\r\n')).hexdigest() != OVERVIEW_PALETTE_REGISTRY_SHA256:
        raise AssertionError('Historical overview palette registry SHA-256 mismatch')
    record = json.loads(palette)
    transition, = record.pop('reviewedTransitions')
    if (record != json.loads(expected_registry)
            or record['baselineCommit'] != git('rev-parse', 'baseline-before-overhaul').stdout.strip()
            or transition['path'] != WORKFLOW_TEST or transition['oldSha256'] != WORKFLOW_COMPATIBILITY_SHA256):
        raise AssertionError('Overview palette transition differs from its historical approval')
    approved = {entry['path']: entry['sha256'] for entry in record['files']}
    approved[WORKFLOW_TEST] = transition['newSha256']
    if set(approved) != {DASHBOARD_HEADERS_TEST, WORKFLOW_TEST} or not set(approved).issubset(oldtests):
        raise AssertionError('Approved legacy test path set changed')
    for path, ref in ((WORKFLOW_TEST, OVERVIEW_PALETTE_COMMIT), (DASHBOARD_HEADERS_TEST, B03_BASE)):
        historical_bytes = git_blob(ref, path).replace(b'\n', b'\r\n')
        if hashlib.sha256(historical_bytes).hexdigest() != approved[path]:
            raise AssertionError('Historical approved test SHA-256 mismatch: ' + path)

    # Keep the original approval record and both versions of the ring layout verifiable.
    palette_history = (OVERVIEW_PALETTE_COMMIT, previous)
    ring_blob = git_blob(OVERVIEW_RING_COMMIT, APPROVED_TEST_REGISTRY)
    if hashlib.sha256(ring_blob.replace(b'\n', b'\r\n')).hexdigest() != OVERVIEW_RING_REGISTRY_SHA256:
        raise AssertionError('Historical overview ring registry SHA-256 mismatch')
    latest = json.loads(ring_blob)
    transitions = latest.pop('reviewedTransitions')
    if (latest != record or transitions[:1] != [transition]
            or [item['path'] for item in transitions[1:]] != [WORKFLOW_TEST, DASHBOARD_HEADERS_TEST]):
        raise AssertionError('Overview ring transitions differ from the approved registry history')
    for update in transitions[1:]:
        path = update['path']
        if update['oldSha256'] != approved[path]:
            raise AssertionError('Overview ring transition starts from the wrong approved bytes: ' + path)
        ring_bytes = git_blob(OVERVIEW_RING_COMMIT, path).replace(b'\n', b'\r\n')
        if hashlib.sha256(ring_bytes).hexdigest() != update['newSha256']:
            raise AssertionError('Historical overview ring test SHA-256 mismatch: ' + path)
        approved[path] = update['newSha256']

    reviewed = verify_a3_review(git, ring_blob, approved, palette_history)
    if set(reviewed) != set(A3_TESTS) | set(TEN_TESTS) or not (set(A3_TESTS) - {A3_IDLE_TEST}).issubset(oldtests):
        raise AssertionError('A3 legacy test path set changed')
    if git('diff', '--cached', '--name-only', 'HEAD', '--', APPROVED_TEST_REGISTRY, *oldtests).stdout.strip():
        raise AssertionError('Staged existing-test or approval-registry changes need a new reviewed commit')
    changed = git('diff', '--name-only', 'baseline-before-overhaul', '--', *oldtests).stdout.splitlines()
    if set(changed) - set(reviewed):
        raise AssertionError('Unapproved existing test source changed: ' + ', '.join(sorted(set(changed) - set(reviewed))))
    return reviewed, changed


def verify_a3_review(git, ring_blob, ring_hashes, palette_history):
    """Require one reviewed change for every A3 test, retaining the full prior history."""
    import hashlib

    ring_history = (OVERVIEW_RING_COMMIT, *palette_history)
    revision = NINE_COMMIT
    previous_registry = git_blob(revision, APPROVED_TEST_REGISTRY)
    if hashlib.sha256(previous_registry.replace(b'\n', b'\r\n')).hexdigest() != A3_REGISTRY_SHA256:
        raise AssertionError('Historical nine-entry registry differs')
    if git('merge-base', A3_REVIEW_BASE, revision).stdout.strip() != A3_REVIEW_BASE:
        raise AssertionError('A3 review does not descend from the audited source history')
    files = git('diff', '--no-renames', '--name-only', revision+'^', revision).stdout.splitlines()
    if set(files) != {APPROVED_TEST_REGISTRY, 'tools/run_phase0.py', *A3_TESTS}:
        raise AssertionError('A3 review must contain exactly its registry, runner and reviewed tests')
    record = json.loads(git_blob(revision, APPROVED_TEST_REGISTRY))
    changes = record.pop('a3Transitions')
    if record != json.loads(ring_blob) or [item['path'] for item in changes] != list(A3_TESTS):
        raise AssertionError('Historical registry or A3 approval list differs')

    idle_hash, idle_previous = OFFICE_TEST_APPROVALS[A3_IDLE_TEST]
    histories = {
        WORKFLOW_TEST: ring_history,
        DASHBOARD_HEADERS_TEST: (OVERVIEW_RING_COMMIT,),
        A3_IDLE_TEST: (WORKFLOW_COMPATIBILITY_COMMIT, *idle_previous),
    }
    prior_hashes = {**ring_hashes, A3_IDLE_TEST: idle_hash}
    reviewed = {}
    for change in changes:
        path = change['path']
        base = PHASE1C_BASE if path == A3_IDLE_TEST else B03_BASE
        history = histories.get(path, ())
        previous = history[0] if history else base
        old_bytes = git_blob(previous, path).replace(b'\n', b'\r\n')
        old_hash = hashlib.sha256(old_bytes).hexdigest()
        if (change['oldSha256'] != old_hash or prior_hashes.get(path, old_hash) != old_hash
                or change['newSha256'] == old_hash):
            raise AssertionError('A3 prior approved content does not match: ' + path)
        if path == WORKFLOW_TEST:
            historical = git_blob(revision, path).replace(b'\n', b'\r\n')
            if hashlib.sha256(historical).hexdigest() != change['newSha256']:
                raise AssertionError('Historical nine-entry workflow differs')
            reviewed[path] = change['newSha256']
            continue
        updated = verify_prior_update(git, path, base, change['newSha256'], prior_history=history)
        if updated != revision:
            raise AssertionError('A3 tests must share the registry commit: ' + path)
        reviewed[path] = change['newSha256']
    # The reviewed transition spans exactly three assertions/registries plus the guards.
    latest = TEN_COMMIT
    ten_registry = git_blob(latest, APPROVED_TEST_REGISTRY)
    if hashlib.sha256(ten_registry.replace(b'\n', b'\r\n')).hexdigest() != TEN_REGISTRY_SHA256:
        raise AssertionError('Historical ten-entry registry differs')
    if git('merge-base', NINE_COMMIT, latest).stdout.strip() != NINE_COMMIT:
        raise AssertionError('Ten-entry review must follow the approved nine-entry revision')
    files = git('diff', '--no-renames', '--name-only', latest+'^', latest).stdout.splitlines()
    if set(files) != {APPROVED_TEST_REGISTRY, 'tools/run_phase0.py', *TEN_TESTS}:
        raise AssertionError('Ten-entry review must contain exactly five paths')
    current = json.loads(ten_registry)
    transitions = current.pop('tenTransitions')
    if current != json.loads(previous_registry) or [t['path'] for t in transitions] != list(TEN_TESTS):
        raise AssertionError('Previous registry or ten-entry path set differs')
    for change in transitions:
        path = change['path']
        if path == WORKFLOW_TEST:
            old = reviewed[path]
        else:
            old, earlier = OFFICE_TEST_APPROVALS[path]
            # These two paths received their last office approval in different commits.
            previous = {
                'tests/browser_phase0_formulas.py': '767f49590eae824f359e078e829cfae31262e0cc',
                'tests/phase0_known_differences.json': WORKFLOW_COMPATIBILITY_COMMIT,
            }[path]
            base, history = PHASE1C_BASE, (previous, *earlier)
        raw = git_blob(NINE_COMMIT, path).replace(b'\n', b'\r\n')
        if (old != change['oldSha256'] or hashlib.sha256(raw).hexdigest() != old
                or change['newSha256'] == old):
            raise AssertionError('Ten-entry prior bytes differ: ' + path)
        if path == WORKFLOW_TEST:
            historical = git_blob(latest, path).replace(b'\n', b'\r\n')
            if hashlib.sha256(historical).hexdigest() != change['newSha256']:
                raise AssertionError('Historical ten-entry workflow differs')
            reviewed[path] = change['newSha256']
            continue
        updated = verify_reviewed_test_update(git, path, base, change['newSha256'], prior_history=history)
        if updated != latest:
            raise AssertionError('Ten-entry approval must be atomic')
        reviewed[path] = change['newSha256']

    # Only the registry and workflow have one additional approved transition.
    history = (TEN_COMMIT, NINE_COMMIT, *ring_history)
    revision = verify_prior_update(git, APPROVED_TEST_REGISTRY, B03_BASE, ELEVEN_REGISTRY_SHA256,
                                           prior_history=history)
    if git('merge-base', TEN_COMMIT, revision).stdout.strip() != TEN_COMMIT:
        raise AssertionError('Eleven-entry review must follow the ten-entry revision')
    files = git('diff', '--no-renames', '--name-only', revision+'^', revision).stdout.splitlines()
    if set(files) != {APPROVED_TEST_REGISTRY, 'tools/run_phase0.py', WORKFLOW_TEST}:
        raise AssertionError('Eleven-entry review must contain exactly three paths')
    record = json.loads(git_blob(revision, APPROVED_TEST_REGISTRY))
    change, = record.pop('elevenTransitions')
    if (record != json.loads(ten_registry) or change['path'] != WORKFLOW_TEST
            or change['oldSha256'] != reviewed[WORKFLOW_TEST] or change['newSha256'] == change['oldSha256']):
        raise AssertionError('Previous registry or eleven-entry workflow transition differs')
    updated = verify_reviewed_test_update(git, WORKFLOW_TEST, B03_BASE, change['newSha256'], prior_history=history)
    if updated != revision:
        raise AssertionError('Eleven-entry approval must be atomic')
    reviewed[WORKFLOW_TEST] = change['newSha256']
    return reviewed


def verify_b03_protection(oldtests, *, reviewed_late_paths=()):
    import hashlib
    registry = APPROVED_TEST_REGISTRY
    workflow = WORKFLOW_TEST

    def git_bytes(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.PIPE)

    def blob(ref, path):
        return git_bytes('cat-file', 'blob', ref + ':' + path)

    for older, newer in ((B03_FIRST, B03_HANDOFF), (B03_HANDOFF, B03_BASE), (B03_BASE, 'HEAD')):
        try:
            git_bytes('merge-base', '--is-ancestor', older, newer)
        except subprocess.CalledProcessError as error:
            raise AssertionError(f'Missing base or invalid ancestor chain: {older} -> {newer}') from error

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

    frozen = sorted({registry, workflow, *oldtests, *B03_HISTORY_BLOBS} - set(reviewed_late_paths))
    if (git_bytes('log', '--full-history', '--format=%H', B03_BASE + '..HEAD', '--', *frozen)
            or git_bytes('diff', '--name-only', B03_BASE, '--', *frozen)
            or git_bytes('diff', '--cached', '--name-only', B03_BASE, '--', *frozen)):
        raise AssertionError('Frozen registry or locked test changed after B03')
    for path in sorted({registry, workflow, *B03_HISTORY_BLOBS} - set(reviewed_late_paths)):
        target = ROOT / path
        if target.is_symlink() or not target.is_file() or target.read_bytes() != blob(B03_BASE, path).replace(b'\n', b'\r\n'):
            raise AssertionError('Frozen raw working-tree bytes changed: ' + path)


PHASE2_END = 'd51f709f04fcc8cef93e04bddd088e9c731ad978'
PHASE1C_BASE = 'a4682e577219b5193600f5563e71f2c6841bc774'
PHASE2_SOURCE = {'medical_admin/server.py', 'medical_admin/attachments.py', 'medical_admin/static/app.js', 'medical_admin/static/office.js',
        'medical_admin/static/style.css', 'medical_admin/static/index.html',
        'medical_admin/static/contacts.js', 'medical_admin/static/contacts.css',
        'medical_admin/static/styleguide.html', 'medical_admin/static/styleguide.js',
        'medical_admin/static/styleguide.css'}
PHASE1C_SOURCE = PHASE2_SOURCE | {
    'medical_admin/db.py', 'medical_admin/schema.py', 'medical_admin/office.py',
    'medical_admin/excel.py', 'medical_admin/metrics.py', 'medical_admin/migrations.py',
    'medical_admin/static/office.css',
}


TEN_SOURCE = PHASE1C_SOURCE | {
    'medical_admin/technology.py', 'medical_admin/backup.py', 'medical_admin/brief.py',
    'medical_admin/static/technology.js', 'medical_admin/static/data-tools.js',
    'medical_admin/static/workspaces.css',
}


QUALITY_BASE = '1b812ea2828b586698cc203ce112ca33b02d583e'
QUALITY_SOURCE = TEN_SOURCE | {
    'medical_admin/modules.py', 'medical_admin/static/workspaces.js',
    'medical_admin/quality.py', 'medical_admin/quality_cases.py', 'medical_admin/quality_vte.py',
    'medical_admin/static/quality.js', 'medical_admin/static/quality-ui.js',
    'medical_admin/static/quality-dispatch.js', 'medical_admin/static/quality.css',
}
ICON_BASE = '3f6e19e0c8cd3dba1264ee463d7e4de23faaeb90'
INTEGRATED_SOURCE = QUALITY_SOURCE | {'medical_admin/static/login.html'}


def verify_source_scope(git, *, include_allowed=False):
    for older, newer in ((PHASE2_END, PHASE1C_BASE), (PHASE1C_BASE, 'HEAD')):
        if git('merge-base', older, newer).stdout.strip() != older:
            raise AssertionError(f'Invalid source-scope ancestor chain: {older} -> {newer}')

    def check(paths, allowed, where):
        outside = set(paths) - allowed
        if outside:
            raise AssertionError(f'Outside approved source scope at {where}: {sorted(outside)}')

    # A side branch forked before the boundary does not acquire 1C permissions
    # merely by being merged later. Inspect each commit, including merge diffs.
    later = set(git('rev-list', '--ancestry-path', PHASE1C_BASE+'..HEAD').stdout.splitlines())
    integrated = set(git('rev-list', '--ancestry-path', NINE_COMMIT+'..HEAD').stdout.splitlines()
                     ) if NINE_COMMIT in later else set()
    quality = set(git('rev-list', '--ancestry-path', QUALITY_BASE+'..HEAD').stdout.splitlines()
                  ) if QUALITY_BASE in integrated else set()
    icon = set(git('rev-list', '--ancestry-path', ICON_BASE+'..HEAD').stdout.splitlines()
               ) if ICON_BASE in quality else set()
    history = git('log', '--full-history', '--diff-merges=separate', '--no-renames',
                  '--name-only', '--format=@%H', 'baseline-before-overhaul..HEAD',
                  '--', 'medical_admin/').stdout
    changed = set()
    commit = None
    for line in history.splitlines():
        if line.startswith('@'):
            commit = line[1:]
        elif line:
            bounds = PHASE1C_SOURCE if commit in later else PHASE2_SOURCE
            if commit in integrated:
                bounds = TEN_SOURCE
            if commit in quality:
                bounds = INTEGRATED_SOURCE if commit in icon else QUALITY_SOURCE
            check([line], bounds, commit)
            changed.add(line)

    # Paths with the same blob at the boundary and HEAD retain the old
    # cumulative diff exactly. The commit walk above also sees reverted edits.
    post = git('diff', '--no-renames', '--name-only', PHASE1C_BASE, 'HEAD',
               '--', 'medical_admin/').stdout.splitlines()
    exclusions = [':(exclude,literal)' + path for path in post]
    historical = git('diff', 'baseline-before-overhaul..HEAD', '--no-renames', '--name-only',
                     '--', 'medical_admin/', *exclusions).stdout.splitlines()
    check(historical, PHASE2_SOURCE, PHASE1C_BASE)

    current = TEN_SOURCE if NINE_COMMIT in later else PHASE1C_SOURCE
    if QUALITY_BASE in integrated:
        current = INTEGRATED_SOURCE if ICON_BASE in quality else QUALITY_SOURCE
    for scope in ((), ('--cached',)):
        paths = git('diff', *scope, '--no-renames', '--name-only', '--', 'medical_admin/').stdout.splitlines()
        check(paths, current, 'working tree or index')
        changed.update(paths)
    untracked = git('ls-files', '--others', '--exclude-standard', '-z', '--', 'medical_admin/').stdout
    paths = set(filter(None, untracked.split('\0')))
    check(paths, current, 'untracked files')
    changed.update(paths)
    return (changed, current) if include_allowed else changed


def phase1_protection():
    """Check source scope, frozen test history and private-data isolation."""
    import hashlib
    from check_phase0 import git
    changed, allowed = verify_source_scope(git, include_allowed=True)
    protection_tool = 'tools/check_phase0.py'
    if (git('diff', '6aef540', '--name-only', '--', protection_tool).stdout.strip()
            or git('diff', '--cached', '--name-only', 'HEAD', '--', protection_tool).stdout.strip()):
        raise AssertionError('Frozen protection tool changed: ' + protection_tool)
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
    visual = verify_visual_review(git)
    approved, tests_changed = verify_cockpit_compatibility(git, [path for path in oldtests if path not in OFFICE_TEST_APPROVALS])
    office_digests = {}
    for path, (digest, prior_history) in OFFICE_TEST_APPROVALS.items():
        if path == A3_IDLE_TEST or path in TEN_TESTS:
            # The complete additional histories were verified together, above.
            office_digests[path] = approved[path]
        else:
            verify_prior_update(git, path, PHASE1C_BASE, digest, prior_history=prior_history)
            office_digests[path] = digest
    verify_b03_protection(oldtests, reviewed_late_paths=(APPROVED_TEST_REGISTRY, *approved, *office_digests, *visual))
    approved.update(office_digests)
    approved.update(visual)
    tests_changed = sorted(set(tests_changed) | (set(oldtests) & office_digests.keys()))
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
    return dict(mode='phase1A-phase2-phase1C-source-scope',allowedSourceFiles=sorted(allowed),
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
    with ExitStack() as cleanup:
        # POSIX cleanup opens child directories relative to a directory descriptor.
        # Keep the test process inside the sandbox until its temporary files are gone.
        if os.name == 'posix':
            cleanup.callback(os.chdir, Path.cwd())
        sandbox = cleanup.enter_context(tempfile.TemporaryDirectory(prefix='medical-phase0-'))
        if os.name == 'posix':
            os.chdir(sandbox)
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
