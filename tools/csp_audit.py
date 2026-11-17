"""Observe current and report-only CSP, without hiding functional failures."""
import json


class CSPAudit:
    def __init__(self): self.events = []

    def attach(self, context):
        def record(source, event):
            self.events.append(event)
        context.expose_binding('__phase0CspRecord', record)
        context.add_init_script("""document.addEventListener('securitypolicyviolation', e => {
          window.__phase0CspRecord({page:location.pathname+location.hash,
            directive:e.effectiveDirective,disposition:e.disposition,
            sourceFile:e.sourceFile,lineNumber:e.lineNumber,blockedURI:e.blockedURI});
        });""")
        return context

    def write(self, output):
        payload = {'mode':'observation-only until phase1A commit 4',
            'count':len(self.events), 'events':self.events}
        (output/'CSP_AUDIT.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
        print('CSP observations:', len(self.events), '(not the commit-4 zero-violation gate)', flush=True)
