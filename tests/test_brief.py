"""Optional AI integration is exercised solely by a local, synthetic compatible server."""
from contextlib import contextmanager
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from urllib.error import HTTPError

from medical_admin.brief import FIXED_CHECK, Settings, phrases
from medical_admin.db import Conflict, ValidationError
from medical_admin.migrations import migrate_office_workflow
from medical_admin.office import Office
import test_http

KEY = 'synthetic-only-secret-for-local-loopback'


@contextmanager
def provider():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            self.server.calls.append((self.path,data,self.headers.get('Authorization')=='Bearer '+KEY))
            if self.server.mode=='redirect':
                self.send_response(307)
                self.send_header('Location','/another')
                self.end_headers()
                return
            if self.server.mode=='error':
                self.send_response(403)
                self.end_headers()
                self.wfile.write(KEY.encode())
                return
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream' if data['stream'] else 'application/json')
            self.end_headers()
            if not data['stream']:
                self.wfile.write(json.dumps({'choices':[{'message':{'content':'OK'}}]}).encode())
                return
            parts = ['合成简报','\\n进度已核对']
            if self.server.mode=='split':
                parts += [KEY[:9],KEY[9:]]
            for part in parts:
                data={'choices':[{'delta':{'content':part.replace('\\n','\n')}}]}
                self.wfile.write(('data: '+json.dumps(data,ensure_ascii=False)+'\n\n').encode('utf-8'))
                self.wfile.flush()
                if self.server.mode=='paused':
                    self.server.resume.wait(10)
            if self.server.mode!='partial':
                self.wfile.write(b'data: [DONE]\n\n')
        def log_message(self,*args):
            pass
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.resume=threading.Event()
        server.calls=[]
        server.mode='normal'
        server.base=f'http://127.0.0.1:{server.server_port}/v1'
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.resume.set()
            server.shutdown()
            thread.join()


def seed_brief(store):
    service = Office(store)
    migrate_office_workflow(store,service.read()['revision'])
    def change(action,**kw):
        return service.change(dict(action=action,revision=service.read()['revision'],**kw))
    day=store.timestamp()[:10]
    a=change('work-save',item=dict(title='合成甲科 王合成 13800000000 资料核对',owner='合成经办人',
        content='禁止发送正文',date=day))['item_id']
    change('note',id=a,text='未选 会议纪要')
    change('note',id=a,text='陈某合成已提交 02-123456 本地文件.pdf')
    change('upload',id=a,name='内部材料.txt',reported=day,file=base64.b64encode(b'only-local-file-body').decode())
    b=change('work-save',item=dict(title='通知发布',date=day))['item_id']
    c=change('work-save',item=dict(title='会诊培训',date=day))['item_id']
    return dict(start=day,end=day,template='week',revision=service.read()['revision'],
                items=[dict(id=a,notes=[1]),dict(id=c,notes=[])]),b


class BriefHttp(unittest.TestCase):
    request=test_http.HttpWorkflow.request
    tearDown=test_http.HttpWorkflow.tearDown
    path='/api/brief/'

    def setUp(self):
        test_http.HttpWorkflow.setUp(self)
        self.body,self.other=seed_brief(self.store)
        self.provider=self.enterContext(provider())
        self.settings=dict(base=self.provider.base,key=KEY,model='local-model:v1')

    def fail(self,endpoint,body,status=400,**kw):
        with self.assertRaises(HTTPError) as info:
            self.request(self.path+endpoint,body,**kw)
        with info.exception as e:
            self.assertEqual(e.code,status)
            self.assertNotIn(KEY,e.read().decode('utf-8'))

    def save(self):
        result=self.request(self.path+'settings',self.settings)
        self.assertNotIn(KEY,str(result))
        self.assertNotIn(KEY,str(self.request(self.path+'settings')))
        self.assertTrue(result['has_key'])

    def ticket(self):
        preview=self.request(self.path+'preview',self.body)
        return dict(ticket=preview['ticket'],confirmed=True)

    def test_confirmed_preview_only_sends_selected_terms_once(self):
        self.fail('preview',self.body)
        self.save()
        result=self.request(self.path+'preview',self.body)
        self.assertEqual(result['omitted'],1)
        self.assertEqual(result['items'],[{'标题':'资料核对','状态':'待处理','备注':['已提交']}])
        self.assertEqual(self.provider.calls,[])
        ticket=dict(confirmed=True,ticket=result['ticket'])
        self.provider.mode='split'
        output=self.request(self.path+'generate',ticket)
        self.assertNotIn(KEY.encode(),output)
        chunks=[json.loads(line) for line in output.splitlines()]
        self.assertEqual(chunks[-1],dict(done=True))
        self.assertGreater(len(chunks),2)
        self.assertNotIn(KEY,''.join(c.get('delta','') for c in chunks))
        path,call,auth=self.provider.calls[0]
        self.assertEqual(path,'/v1/chat/completions')
        self.assertTrue(auth)
        self.assertTrue(call['stream'])
        self.assertEqual(json.loads(call['messages'][-1]['content']),result['items'])
        self.assertEqual(call['messages'][0]['content'],result['instruction'])
        for forbidden in ('合成甲科','陈某','王合成','手机号','13800000000','合成经办人','本地文件',
                          '内部材料','only-local-file-body','通知发布','会诊','培训','会议纪要','禁止发送正文'):
            self.assertNotIn(forbidden,str(call))
        self.fail('generate',ticket,409)
        self.assertEqual(len(self.provider.calls),1)
        self.assertNotIn(KEY.encode(),self.store.backup(self.server.backups).read_bytes())

    def test_preview_rejects_outside_selection_and_stale_settings(self):
        self.save()
        self.fail('preview',self.body|dict(items=[dict(id=self.other,notes=[0])]))
        self.fail('preview',self.body|dict(items=[dict(id='not-an-id',notes=[])]))
        self.fail('generate',dict(confirmed=False,ticket=''))
        self.fail('generate',dict(confirmed=True,ticket='synthetic'),token=False,status=403)
        ticket=self.ticket()
        self.save()
        self.fail('generate',ticket,409)
        ticket=self.ticket()
        office=Office(self.store)
        office.change(dict(action='note',revision=self.body['revision'],id=self.other,text='新增进展'))
        self.fail('generate',ticket,409)
        self.fail('preview',self.body,409)
        self.assertEqual(self.provider.calls,[])

    def test_test_connection_cannot_transmit_selection_redirect_or_move_key(self):
        self.save()
        self.fail('test',self.body)
        self.assertTrue(self.request(self.path+'test',{})['ok'])
        call=self.provider.calls[0][1]
        self.assertEqual(call['messages'],[dict(role='user',content=FIXED_CHECK)])
        self.provider.mode='redirect'
        self.fail('test',{})
        self.assertEqual(len(self.provider.calls),2)
        self.provider.mode='error'
        self.fail('test',{})
        self.fail('settings',dict(base='https://example.invalid/v1',key='',model='x'))
        for base in ('http://example.invalid/v1','file:///tmp','https://key@host/path',
                     'https://example.invalid/?api_key=x','http://127.0.0.1:999999'):
            with self.assertRaises(ValidationError):
                Settings(base,'local','')
        self.assertNotIn(KEY,repr(Settings(self.provider.base,'local',KEY)))
        cleared=self.request(self.path+'settings',{'disable':True})
        self.assertFalse(cleared['configured'])
        self.assertFalse(self.server.brief.path.exists())

    def test_broken_stream_has_no_success_marker(self):
        self.save()
        self.provider.mode='partial'
        events=[json.loads(line) for line in self.request(self.path+'generate',self.ticket()).splitlines()]
        self.assertIn('error',events[-1])
        self.assertNotIn('done',events[-1])
        self.assertEqual(phrases('王合成 user@example.invalid 101 材料汇总.pdf'),'')

    def test_conservative_phrases_and_ticket_expiry(self):
        from unittest.mock import patch
        self.assertEqual(phrases('尚未提交，资料核对还未完成'),'未提交、资料核对、未完成')
        self.assertEqual(phrases('没有提交。并非已完成，不再报送，已反馈？'),'')
        self.save()
        ticket=self.ticket()
        review,=self.server.brief.reviews.values()
        with patch('medical_admin.brief.time.monotonic',return_value=review[0]+1):
            with self.assertRaises(Conflict):
                self.server.brief.authorize(next(iter(self.server.brief.reviews)),ticket)
        self.fail('generate',ticket,409)
        self.assertEqual(self.provider.calls,[])

    def test_restore_invalidates_preview_even_at_same_revision(self):
        self.save()
        snapshot=self.store.backup(self.server.backups).read_bytes()
        ticket=self.ticket()
        self.assertTrue(self.server.brief.reviews)
        self.request('/api/restore',dict(file=base64.b64encode(snapshot).decode()))
        self.assertEqual(self.server.brief.reviews,{})
        self.fail('generate',ticket,409)
        self.assertFalse(self.provider.calls)
