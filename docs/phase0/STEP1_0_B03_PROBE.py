"""Step 1.0 pre-edit evidence; original B03 flow, synthetic temporary data only."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'tools'),str(ROOT/'tests')]
from run_phase0 import install_guard
from phase0_support import fixed_clock, NOW, ready
import browser_workflow
from medical_admin import db
from playwright.sync_api import Browser, BrowserContext

EXPECTED_NAV=['全院总览','日常办公','科室管理','病区与床位','新员工轮转','院内通讯录','数据管理']
VIEWPORTS=[(1440,1050),(1920,1080),(1440,1080),(1280,1080),(1024,1080)]
MEASURE=r'''cards=>cards.map(card=>{
 const rect=card.getBoundingClientRect(),body=card.querySelector('.panel-body'),style=getComputedStyle(card);
 const contentRects=[];
 const visible=e=>{const s=getComputedStyle(e);return s.display!=='none'&&s.visibility!=='hidden'&&!e.closest('.sr-only,[hidden],[aria-hidden="true"]')};
 const walker=document.createTreeWalker(body,NodeFilter.SHOW_TEXT);
 let text;while(text=walker.nextNode()){
  if(!text.textContent.trim()||!visible(text.parentElement))continue;
  const range=document.createRange();range.selectNodeContents(text);
  for(const r of range.getClientRects())if(r.width>0&&r.height>0)contentRects.push({top:r.top,bottom:r.bottom,left:r.left,right:r.right,text:text.textContent.trim().slice(0,60)});
 }
 for(const e of body.querySelectorAll('img,svg,progress,input'))if(visible(e)){
  const r=e.getBoundingClientRect();if(r.width&&r.height)contentRects.push({top:r.top,bottom:r.bottom,left:r.left,right:r.right,text:e.tagName});
 }
 const contentBottom=Math.max(...contentRects.map(r=>r.bottom));
 const clientBottom=rect.top+card.clientTop+card.clientHeight;
 const scrollers=[card,...card.querySelectorAll('*')].filter(visible).filter(e=>['auto','scroll'].includes(getComputedStyle(e).overflowY)&&e.scrollHeight>e.clientHeight+1).map(e=>({tag:e.tagName,className:e.className,clientHeight:e.clientHeight,scrollHeight:e.scrollHeight,overflowY:getComputedStyle(e).overflowY}));
 const clips=[];
 const tw=document.createTreeWalker(body,NodeFilter.SHOW_TEXT);
 while(text=tw.nextNode()){
  if(!text.textContent.trim()||!visible(text.parentElement))continue;
  const range=document.createRange();range.selectNodeContents(text);
  for(const r of range.getClientRects()){
   let parent=text.parentElement;
   while(parent&&card.contains(parent)){
    const s=getComputedStyle(parent),b=parent.getBoundingClientRect();
    const x=['hidden','clip','auto','scroll'].includes(s.overflowX)&&(r.left<b.left-1||r.right>b.right+1);
    const y=['hidden','clip','auto','scroll'].includes(s.overflowY)&&(r.top<b.top-1||r.bottom>b.bottom+1);
    if(x||y){clips.push({text:text.textContent.trim().slice(0,60),ancestor:parent.className,horizontal:x,vertical:y});break;}
    if(parent===card)break;parent=parent.parentElement;
   }
  }
 }
 const gap=clientBottom-contentBottom;
 return {title:card.querySelector('h3').textContent,rectHeight:rect.height,clientHeight:card.clientHeight,scrollHeight:card.scrollHeight,overflowY:style.overflowY,
   body:{clientHeight:body.clientHeight,scrollHeight:body.scrollHeight,overflowY:getComputedStyle(body).overflowY},
   contentBottom,clientBottom,bottomGap:gap,scrollContainers:scrollers,clippedContent:clips,
   passes:gap>=0&&gap<=40&&scrollers.length===0&&clips.length===0};
})'''

def main():
    out=ROOT/'docs/phase0'
    report=dict(clock=NOW.isoformat(),timezone='+08:00',thresholdPx=40,measurements=[])
    os.environ.setdefault('CHROMIUM_PATH',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    original_context=Browser.new_context
    original_page=BrowserContext.new_page
    def context(browser,*a,**kw):
        kw['timezone_id']='Asia/Shanghai';kw['reduced_motion']='reduce';return original_context(browser,*a,**kw)
    def page(context,*a,**kw):
        p=original_page(context,*a,**kw);p.clock.set_fixed_time(NOW);return p
    with tempfile.TemporaryDirectory(prefix='medical-step1-probe-') as folder:
        tempfile.tempdir=folder;os.environ['TEMP']=os.environ['TMP']=folder;install_guard(folder)
        with fixed_clock(),patch.object(browser_workflow,'date',db.date),patch.object(Browser,'new_context',context),patch.object(BrowserContext,'new_page',page):
            cls=browser_workflow.WorkflowBrowser
            cls.setUpClass()
            case=cls('test_cockpit_fixed_cards_with_25_departments_and_filter')
            try:
                case.setUp()
                nav=[t.strip() for t in case.page.locator('#nav a').all_text_contents()]
                report['navigation']=nav
                report['navigationMatches']=nav==EXPECTED_NAV
                print('DOM_NAV='+json.dumps(nav,ensure_ascii=False),flush=True)
                if nav!=EXPECTED_NAV:
                    (out/'STEP1_0_B03_MEASUREMENTS.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                    raise RuntimeError('STOP: actual navigation differs from approved order')
                try:case.test_cockpit_fixed_cards_with_25_departments_and_filter()
                except AssertionError as error:
                    report['originalAssertion']=str(error)
                    if 'not less than or equal to 320' not in str(error):raise
                else:report['originalAssertion']='passed'
                for width,height in VIEWPORTS:
                    case.page.set_viewport_size(dict(width=width,height=height));ready(case.page)
                    measured=case.page.locator('.cockpit-secondary > section').evaluate_all(MEASURE)
                    name=f'step1.0-b03-{width}x{height}.png';dest=out/name
                    case.page.locator('.cockpit-secondary').screenshot(path=str(dest),animations='disabled')
                    report['measurements'].append(dict(viewport=dict(width=width,height=height),cards=measured,
                        screenshot=name,sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),bytes=dest.stat().st_size))
                    print(f'{width}x{height}: '+json.dumps([(r['title'],r['rectHeight'],round(r['bottomGap'],2),r['passes']) for r in measured],ensure_ascii=False),flush=True)
                report['allPass']=all(card['passes'] for item in report['measurements'] for card in item['cards'])
                report['screenshotBytes']=sum(item['bytes'] for item in report['measurements'])
                case.tearDown()
            finally:case.doCleanups();cls.tearDownClass()
    (out/'STEP1_0_B03_MEASUREMENTS.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('B03_ALL_PASS='+str(report['allPass']),flush=True)

if __name__=='__main__':main()
