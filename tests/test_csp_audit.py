"""Collector self-check: same-origin PDF stays in the gate; extension frame does not."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from csp_audit import CSPAudit, classify_event
from run_phase0 import classify

class CSPCollector(unittest.TestCase):
    def test_pdf_application_and_viewer_events_have_distinct_gate_results(self):
        for url,expected in [('http://127.0.0.1:1234/api/office/file?id=synthetic&view=1',1),
            ('chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html',0)]:
            with self.subTest(document=url),tempfile.TemporaryDirectory() as folder:
                callbacks={}
                context=SimpleNamespace(expose_binding=lambda name,fn:callbacks.update(record=fn),add_init_script=lambda script:None,on=lambda *args:None)
                collector=CSPAudit();collector.attach(context)
                frame=SimpleNamespace(url=url);page=SimpleNamespace(main_frame=frame)
                callbacks['record']({'frame':frame,'page':page},dict(documentURL=url,directive='script-src',sourceFile='',lineNumber=4,disposition='enforce',blockedURI='eval'))
                result=collector.write(Path(folder))
                self.assertEqual(result['applicationCount'],expected)
                self.assertEqual(result['viewerInternalCount'],1-expected)
                _,code=classify({'csp':result},{'knownFailures':{},'expectedFailures':{}},False)
                self.assertEqual(code,expected)


class BuiltinDocumentClassification(unittest.TestCase):
    def test_narrow_exception_table(self):
        base=dict(documentURL='http://127.0.0.1:1234/api/office/file?id=x&view=1',contentType='image/png',sourceFrame='application-main',directive='style-src-attr',blockedURI='inline',sourceFile='')
        cases=[('png',{},False),('text',dict(contentType='text/plain; charset=utf-8'),False),
            ('html',dict(contentType='text/html'),True),('pdf',dict(contentType='application/pdf'),True),
            ('script',dict(directive='script-src'),True),('other-path',dict(documentURL='http://127.0.0.1:1234/other?view=1'),True),
            ('download',dict(documentURL='http://127.0.0.1:1234/api/office/file?id=x'),True),
            ('subframe',dict(sourceFrame='application-subframe'),True),('source-present',dict(sourceFile='app.js'),True),
            ('external-block',dict(blockedURI='https://example.invalid'),True),('missing-type',dict(contentType=''),True),
            ('unknown-type',dict(contentType='application/octet-stream'),True),('duplicate-view',dict(documentURL='http://127.0.0.1:1234/api/office/file?view=1&view=0'),True)]
        for name,change,expected in cases:
            with self.subTest(name=name):
                event=dict(base,**change);classify_event(event)
                self.assertEqual(event['applicationGate'],expected)
                self.assertEqual(event['category'],'application' if expected else 'browser-generated-style')

class ResponseAssociation(unittest.TestCase):
    def test_response_type_is_required_and_tied_to_frame_and_url(self):
        collector=CSPAudit();callbacks={}
        context=SimpleNamespace(expose_binding=lambda name,fn:callbacks.update(record=fn),add_init_script=lambda script:None,on=lambda name,fn:callbacks.update(response=fn))
        collector.attach(context)
        url='http://127.0.0.1:1234/api/office/file?id=x&view=1'
        frame=SimpleNamespace(url=url);page=SimpleNamespace(main_frame=frame)
        collector.documents[url]=dict(attachmentName='synthetic.jpg',attachmentExtension='.jpg')
        event=dict(documentURL=url,directive='style-src-attr',sourceFile='',lineNumber=0,disposition='enforce',blockedURI='inline')
        callbacks['record']({'frame':frame,'page':page},dict(event))  # Missing response must fail closed.
        response=SimpleNamespace(request=SimpleNamespace(is_navigation_request=lambda:True),frame=frame,url=url,all_headers=lambda:{'content-type':'image/jpeg'})
        callbacks['response'](response)
        callbacks['record']({'frame':frame,'page':page},dict(event))
        response.all_headers=lambda:{'content-type':'application/pdf'}
        callbacks['response'](response)
        callbacks['record']({'frame':frame,'page':page},dict(event))
        response.all_headers=lambda:{'content-type':'image/jpeg'}
        callbacks['response'](response)
        with tempfile.TemporaryDirectory() as folder:
            result=collector.write(Path(folder))
        self.assertEqual(result['browserGeneratedStyleCount'],1)
        self.assertEqual(collector.events[0]['attachmentExtension'],'.jpg')
        self.assertEqual(result['applicationCount'],2)
        self.assertEqual(collector.events[1]['contentType'],'image/jpeg')
        self.assertEqual(collector.events[2]['contentType'],'application/pdf')
        _,code=classify({'screenshots':dict(exitCode=1)},{'knownFailures':{},'expectedFailures':{}},False)
        self.assertEqual(code,1)

if __name__=='__main__':unittest.main()
