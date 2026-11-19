"""Four-width synthetic grade typography evidence; cache output only."""
import json
import os
from pathlib import Path
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'tools')]
from make_fixture_db import build
from phase0_support import fixed_clock, synthetic_server, prepare_page, login, ready
from playwright.sync_api import sync_playwright

def capture(label):
    output=ROOT/'tools/.cache/phase0/grade-comparison';output.mkdir(parents=True,exist_ok=True)
    evidence=[]
    with tempfile.TemporaryDirectory() as folder:
        store,_=build(Path(folder)/'fixture')
        with fixed_clock(),synthetic_server(store) as (_,url),sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM_PATH',r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
            try:
                for width in (1920,1440,1280,1024):
                    context,page=prepare_page(browser,url,width=width);login(page)
                    page.wait_for_selector('.cockpit-grade-stat')
                    # Same isolated typography stress technique as existing SummaryCards tests.
                    page.evaluate("""() => {const p=state.data.people.find(p=>p.status==='在职');
                        state.data.people=Array.from({length:1234},(_,i)=>({...p,id:'synthetic-grade-'+i,employee_no:String(i),grade:'正高'}));
                        departmentWorkspace.render();}""")
                    ready(page)
                    card=page.locator('.cockpit-grade-card');card.scroll_into_view_if_needed()
                    page.mouse.move(0,0)
                    (output/f'{label}-{width}.png').write_bytes(card.screenshot(animations='disabled'))
                    evidence.append(dict(width=width,buttons=page.locator('.cockpit-grade-stat').evaluate_all("""es=>es.map(e=>{
                        const n=e.querySelector('strong'),r=document.createRange();r.selectNodeContents(n);
                        return {text:n.textContent,digits:getComputedStyle(e).getPropertyValue('--grade-digits'),
                        fontSize:getComputedStyle(n).fontSize,numberWidth:r.getBoundingClientRect().width,
                        available:e.clientWidth,overflow:e.scrollWidth>e.clientWidth+1};})""")))
                    context.close()
            finally:browser.close()
    (output/f'{label}.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(evidence,ensure_ascii=False))
if __name__=='__main__':capture(sys.argv[1])
