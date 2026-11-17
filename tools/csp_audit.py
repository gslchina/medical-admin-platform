"""Observe current and report-only CSP, without hiding functional failures."""
import json
from datetime import datetime, timezone
from collections import Counter
from urllib.parse import urlsplit


class CSPAudit:
    def __init__(self): self.events = []

    def attach(self, context):
        def record(source, event):
            frame=source['frame']
            event['documentURL']=event.get('documentURL',frame.url)
            event['sourceFrame']='viewer-internal' if event['documentURL'].startswith('chrome-extension://') else ('application-main' if frame==source['page'].main_frame else 'application-subframe')
            event['applicationGate']=event['sourceFrame']!='viewer-internal'
            self.events.append(event)
        context.expose_binding('__phase0CspRecord', record)
        context.add_init_script("""document.addEventListener('securitypolicyviolation', e => {
          window.__phase0CspRecord({page:location.pathname+location.hash,documentURL:location.href,
            directive:e.effectiveDirective,disposition:e.disposition,
            sourceFile:e.sourceFile,lineNumber:e.lineNumber,blockedURI:e.blockedURI});
        });""")
        return context

    def write(self, output):
        payload = {'mode':'observation-only until phase1A commit 4',
            'count':len(self.events),
            'applicationCount':sum(e['applicationGate'] for e in self.events),
            'viewerInternalCount':sum(not e['applicationGate'] for e in self.events),
            'events':self.events}
        folder=output/'csp';folder.mkdir(parents=True,exist_ok=True)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        counts=Counter((e['directive'],urlsplit(e['sourceFile']).path,e['lineNumber'],e['disposition'],e['sourceFrame']) for e in self.events)
        summary=[dict(directive=k[0],source=k[1],line=k[2],disposition=k[3],sourceFrame=k[4],count=v) for k,v in sorted(counts.items())]
        for suffix,value in [('',payload),('-summary',summary)]:
            with (folder/(stamp+suffix+'.json')).open('x',encoding='utf-8') as file:
                json.dump(value,file,ensure_ascii=False,indent=2)
        print('CSP archive:',folder/(stamp+'.json'),flush=True)
        print('CSP observations:', len(self.events), '(not the commit-4 zero-violation gate)', flush=True)
