"""Timestamped CSP evidence; narrow browser-generated document style exception."""
import json
from datetime import datetime, timezone
from collections import Counter
from pathlib import PurePosixPath
from urllib.parse import urlsplit, parse_qs, unquote


def classify_event(event):
    url=urlsplit(event.get('documentURL',''))
    mime=event.get('contentType','').split(';',1)[0].strip().lower()
    builtin=(event.get('sourceFrame')=='application-main'
        and url.path=='/api/office/file' and parse_qs(url.query).get('view')==['1']
        and (mime.startswith('image/') or mime=='text/plain')
        and event.get('directive')=='style-src-attr'
        and event.get('blockedURI')=='inline' and event.get('sourceFile')=='')
    category=('viewer-internal' if event.get('sourceFrame')=='viewer-internal'
        else 'browser-generated-style' if builtin else 'application')
    event.update(category=category,applicationGate=category=='application')
    return event


class CSPAudit:
    def __init__(self):
        self.events=[]
        self.responses={}
        self.documents={}
        self.scenario='unspecified browser test'
        self.binding='__phase0CspRecord_'+str(id(self))

    def attach(self, context):
        def response(res):
            if not res.request.is_navigation_request():return
            headers=res.all_headers()
            disposition=headers.get('content-disposition','')
            name=unquote(disposition.split("filename*=UTF-8''",1)[-1]) if "filename*=UTF-8''" in disposition else ''
            self.responses[(id(res.frame),res.url)]=dict(contentType=headers.get('content-type',''),attachmentExtension=PurePosixPath(name).suffix,attachmentName=name)
        context.on('response',response)
        def record(source,event):
            frame=source['frame']
            event['documentURL']=event.get('documentURL',frame.url)
            event['sourceFrame']='viewer-internal' if event['documentURL'].startswith('chrome-extension://') else ('application-main' if frame==source['page'].main_frame else 'application-subframe')
            # Freeze response metadata now; later same-URL navigations must never
            # reclassify historical HTML/PDF events as image document styles.
            event.update(self.responses.get((id(frame),event['documentURL']),{}))
            event.update(self.documents.get(event['documentURL'],{}))
            event.update(frameKey=id(frame),scenario=self.scenario)
            self.events.append(event)
        context.expose_binding(self.binding,record)
        context.add_init_script("""document.addEventListener('securitypolicyviolation',e=>{
          window.BINDING({page:location.pathname+location.hash,documentURL:location.href,
            directive:e.effectiveDirective,disposition:e.disposition,
            sourceFile:e.sourceFile,lineNumber:e.lineNumber,columnNumber:e.columnNumber,
            sample:e.sample,blockedURI:e.blockedURI});
        });""".replace('BINDING',self.binding))
        return context

    def write(self,output):
        for event in self.events:
            classify_event(event)
        payload=dict(mode='target-enforced',count=len(self.events),
            applicationCount=sum(e['applicationGate'] for e in self.events),
            viewerInternalCount=sum(e['category']=='viewer-internal' for e in self.events),
            browserGeneratedStyleCount=sum(e['category']=='browser-generated-style' for e in self.events),events=self.events)
        folder=output/'csp';folder.mkdir(parents=True,exist_ok=True)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        counts=Counter((e['directive'],urlsplit(e['sourceFile']).path,e['lineNumber'],e['disposition'],e['sourceFrame'],e['category'],e.get('contentType','')) for e in self.events)
        summary=[dict(directive=k[0],source=k[1],line=k[2],disposition=k[3],sourceFrame=k[4],category=k[5],contentType=k[6],count=v) for k,v in sorted(counts.items())]
        for suffix,value in [('',payload),('-summary',summary)]:
            with (folder/(stamp+suffix+'.json')).open('x',encoding='utf-8') as file:json.dump(value,file,ensure_ascii=False,indent=2)
        print('CSP archive:',folder/(stamp+'.json'),flush=True)
        print('CSP application violations:',payload['applicationCount'],'viewer internal:',payload['viewerInternalCount'],'browser-generated styles:',payload['browserGeneratedStyleCount'],flush=True)
        return dict(archive=str(folder/(stamp+'.json')),applicationCount=payload['applicationCount'],viewerInternalCount=payload['viewerInternalCount'],browserGeneratedStyleCount=payload['browserGeneratedStyleCount'],exitCode=int(payload['applicationCount']>0))
