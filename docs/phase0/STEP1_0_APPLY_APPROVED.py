"""Apply only the explicitly approved Step 1.0 assertion edits, preserving EOLs."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
NAV=['全院总览','日常办公','科室管理','病区与床位','新员工轮转','院内通讯录','数据管理']

def replace_once(path,old,new):
    raw=path.read_bytes()
    assert raw.count(old)==1,(path,raw.count(old))
    path.write_bytes(raw.replace(old,new,1))

def main():
    evidence=json.loads((ROOT/'docs/phase0/STEP1_0_B03_MEASUREMENTS.json').read_text(encoding='utf-8'))
    assert evidence['navigationMatches'] and evidence['navigation']==NAV
    header=ROOT/'tests/browser_dashboard_headers.py'
    old=b"self.assertEqual(count.locator('strong').evaluate('(e)=>getComputedStyle(e).color'),'rgb(37, 99, 235)')"
    new=b"self.assertEqual(count.locator('strong').evaluate('(e)=>getComputedStyle(e).color'),'rgb(15, 23, 42)' if count.evaluate('(e)=>!!e.closest(\".dashboard-card-header\")') else 'rgb(37, 99, 235)')"
    replace_once(header,old,new)
    workflow=ROOT/'tests/browser_workflow.py'
    eol=b'\r\n' if b'\r\n' in workflow.read_bytes() else b'\n'
    names=json.dumps(NAV,ensure_ascii=False).encode('utf-8')
    for indent,selector in [(b'        ',b'#nav a'),(b'            ',b'.app-header #nav a'),(b'        ',b'.app-header #nav a')]:
        old=indent+b"expect(self.page.locator('"+selector+b"')).to_have_count(6)"
        new=indent+b"expect(self.page.locator('"+selector+b"')).to_have_count(7)"+eol+indent+b"expect(self.page.locator('"+selector+b"')).to_have_text("+names+b")"
        replace_once(workflow,old,new)
    # B03 stays byte-for-byte unchanged because its 40px approval gate failed.
    assert not evidence['allPass'],'B03 needs a separate reviewed edit if this premise changes'
    baseline=subprocess.run(['git','rev-parse','baseline-before-overhaul'],cwd=ROOT,capture_output=True,text=True,check=True).stdout.strip()
    approval=dict(version=1,baselineCommit=baseline,hashAlgorithm='sha256',content='raw-bytes',
        scope='Step 1.0 B01/B02 header totals; B04/B05 seven-item navigation. B03 retained.',
        files=[dict(path=p,sha256=hashlib.sha256((ROOT/p).read_bytes()).hexdigest())
               for p in ['tests/browser_dashboard_headers.py','tests/browser_workflow.py']])
    (ROOT/'docs/phase0/APPROVED_TEST_CHANGES.json').write_text(json.dumps(approval,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
