"""Positive and fail-closed negative checks; simulate tampering in memory only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
import check_phase0 as guard

def main():
    registry=ROOT/'docs/phase0/APPROVED_TEST_CHANGES.json'
    targets=[ROOT/'tests/browser_dashboard_headers.py',ROOT/'tests/browser_workflow.py',registry]
    original_bytes=Path.read_bytes;original_text=Path.read_text;original_file=Path.is_file
    before={str(p.relative_to(ROOT)):hashlib.sha256(original_bytes(p)).hexdigest() for p in targets}
    oldtests=guard.git('ls-tree','-r','--name-only','baseline-before-overhaul','tests/').stdout.splitlines()
    positive=guard.check()
    assert set(positive['changedExistingTests'])=={'tests/browser_dashboard_headers.py','tests/browser_workflow.py'}
    results={'positive':positive,'negativeChecks':{}}
    def rejected(name,expected):
        try:guard.approved_test_changes(oldtests)
        except (AssertionError,RuntimeError) as error:
            assert expected in str(error),(name,str(error))
            results['negativeChecks'][name]=dict(rejected=True,message=str(error))
        else:raise AssertionError('Tampering passed: '+name)
    for target in targets[:2]:
        def altered(p,*a,**kw):
            raw=original_bytes(p,*a,**kw)
            return raw+b'\n' if p==target else raw
        with patch.object(Path,'read_bytes',altered):
            rejected('byte_change_'+target.name,'SHA-256 mismatch')
    def registry_edit(p,*a,**kw):
        text=original_text(p,*a,**kw)
        return text+'\n' if p==registry else text
    with patch.object(Path,'read_text',registry_edit):
        rejected('uncommitted_registry_change','committed reviewed version')
    with patch.object(Path,'is_file',lambda p:False if p==registry else original_file(p)):
        rejected('missing_registry','Missing or unsafe')
    original_git=guard.git
    def unauthorized(*args):
        if args[:3]==('diff','--name-only','baseline-before-overhaul'):
            return subprocess.CompletedProcess(['git'],0,'tests/browser_dashboard_headers.py\ntests/browser_workflow.py\ntests/test_auth.py\n','')
        return original_git(*args)
    with patch.object(guard,'git',unauthorized):
        rejected('other_existing_test_changed','Unapproved existing test source changed')
    def staged(*args):
        if args[:4]==('diff','--cached','--name-only','HEAD'):
            return subprocess.CompletedProcess(['git'],0,'tests/browser_workflow.py\n','')
        return original_git(*args)
    with patch.object(guard,'git',staged):
        rejected('index_only_tampering','Staged existing-test or approval-registry changes')
    def no_changes(*args):
        if args[:3]==('diff','--name-only','baseline-before-overhaul'):
            return subprocess.CompletedProcess(['git'],0,'','')
        return original_git(*args)
    target=targets[0]
    with patch.object(guard,'git',no_changes),patch.object(Path,'read_bytes',altered):
        rejected('byte_mismatch_even_if_git_reports_no_changes','SHA-256 mismatch')
    with patch.object(guard.subprocess,'run',return_value=subprocess.CompletedProcess(['git'],128,'','synthetic Git failure')):
        rejected('git_error_fails_closed','Git verification failed')
    extra=json.loads(original_text(registry,encoding='utf-8'))
    extra['files'].append(dict(path='tests/test_auth.py',sha256='0'*64))
    extra=json.dumps(extra,ensure_ascii=False)+'\n'
    def extra_text(p,*a,**kw):return extra if p==registry else original_text(p,*a,**kw)
    def extra_git(*args):
        if args==('show','HEAD:docs/phase0/APPROVED_TEST_CHANGES.json'):
            return subprocess.CompletedProcess(['git'],0,extra,'')
        return original_git(*args)
    with patch.object(Path,'read_text',extra_text),patch.object(guard,'git',extra_git):
        rejected('committed_registry_cannot_expand_file_scope','exactly the two reviewed files')
    after={str(p.relative_to(ROOT)):hashlib.sha256(original_bytes(p)).hexdigest() for p in targets}
    assert before==after
    results.update(filesUnchanged=True,fileHashes=after,negativeCount=len(results['negativeChecks']))
    (ROOT/'docs/phase0/STEP1_0_LOCK_RESULTS.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Content lock: positive passed;',len(results['negativeChecks']),'tampering cases rejected; no disk mutation')

if __name__=='__main__':main()
