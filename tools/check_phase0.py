"""Read-only Phase 0 Git/ignore/manifest checks; never opens private data."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def git(*args):
    result=subprocess.run(['git',*args],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
    allowed=(0,1) if args and args[0]=='check-ignore' else (0,)
    if result.returncode not in allowed:
        raise RuntimeError('Git verification failed: '+' '.join(args)+': '+result.stderr.strip())
    return result

def check():
    private=['data/medical.sqlite3','medical.sqlite3','medical.sqlite3-wal','medical.sqlite3-shm',
             'backups/placeholder.txt','nested/backups/placeholder.txt','auth.json','.env.local','sample.log']
    public=['docs/phase0/screenshots/overview-1920.png','docs/phase0/screenshots/manifest.json',
            'tools/run_phase0.py','tools/make_fixture_db.py']
    checks={}
    for path in private+public:
        result=git('check-ignore','-v','--no-index','--',path)
        expected=path in private
        if result.returncode not in (0,1) or (result.returncode==0)!=expected:
            raise AssertionError('Unexpected git ignore rule for '+path)
        checks[path]=dict(ignored=expected,rule=result.stdout.strip())
    tracked=git('ls-files','-z').stdout.split('\0')
    bad=[]
    for name in tracked:
        path=Path(name)
        if not name:continue
        if (path.name=='auth.json' or '.sqlite3' in path.name or path.suffix in ('.db','.sqlite')
                or 'backups' in path.parts or path.parts[0]=='data'):bad.append(name)
    if bad:raise RuntimeError('STOP: private data paths already tracked: '+', '.join(bad))
    for args in [('diff','--stat','baseline-before-overhaul..HEAD','--','medical_admin/'),
                 ('diff','--stat','--','medical_admin/'),('diff','--cached','--stat','--','medical_admin/')]:
        if git(*args).stdout.strip():raise AssertionError('Business source changed')
    oldtests=[x for x in git('ls-tree','-r','--name-only','baseline-before-overhaul','tests/').stdout.splitlines() if x]
    if git('diff','baseline-before-overhaul','--',*oldtests).stdout.strip():
        raise AssertionError('Existing test source changed; review every diff first')
    output=ROOT/'docs/phase0/screenshots'
    manifest=json.loads((output/'manifest.json').read_text(encoding='utf-8'))
    assert manifest['timezone']=='+08:00' and len(manifest['files'])==40
    for width in (1920,1440,1280,1024):assert sum(x['viewport']['width']==width for x in manifest['files'])==10
    for item in manifest['files']:
        assert item['timezone']=='+08:00' and item['dateOffsetMinutes']==-480
        if item['retained']:
            data=(output/item['file']).read_bytes()
            assert len(data)==item['bytes'] and hashlib.sha256(data).hexdigest()==item['sha256']
    return dict(ignoreChecks=checks,trackedPrivatePaths=bad,existingTestDiff='',businessDiff='',
                screenshots=manifest['capturedCount'],screenshotBytes=manifest['totalGeneratedBytes'],timezone='+08:00')

if __name__=='__main__':print(json.dumps(check(),ensure_ascii=False,indent=2))
