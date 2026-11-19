"""Phase1A output contexts, real Chrome with synthetic persisted records."""
import base64
import json
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parent))
from browser_web_security import WebSecurityBrowser
from test_web_security import WebSecurity
from medical_admin.auth import COOKIE
from medical_admin.db import ValidationError
from medical_admin.office import Office
from playwright.sync_api import expect

class OutputSecurity(unittest.TestCase):
    setUpClass=classmethod(WebSecurityBrowser.setUpClass.__func__)
    tearDownClass=classmethod(WebSecurityBrowser.tearDownClass.__func__)
    stop=WebSecurity.stop
    request=WebSecurity.request

    def setUp(self):
        WebSecurity.setUp(self)
        self.context=self.browser.new_context(viewport={'width':1440,'height':1080})
        self.context.add_cookies([{'name':COOKIE,'value':self.session,'url':self.base}])
        self.addCleanup(self.context.close)
        self.page=self.context.new_page();self.errors=[];self.violations=[]
        self.page.on('pageerror',lambda e:self.errors.append(str(e)))
        self.page.expose_function('__outputCsp',lambda e:self.violations.append(e))
        self.page.add_init_script("document.addEventListener('securitypolicyviolation',e=>window.__outputCsp({directive:e.effectiveDirective,disposition:e.disposition}));")

    def save(self,entity,data):
        return self.store.apply([dict(entity=entity,effective='2025-01-01',data=data)])['ids'][0]

    def clean_dom(self):
        self.assertEqual(self.page.locator('[onerror],[onload],[data-xss-probe],tag,script:not([src])').count(),0)
        self.assertIsNone(self.page.evaluate('() => window.__xss'))
        self.assertEqual(self.errors,[])
        self.assertEqual(self.violations,[])

    def test_saved_fields_search_details_edit_history_and_office(self):
        payloads=['<img src=x onerror="window.__xss=1">','"><script>window.__xss=1</script>',
            "mixed \" quote ' & <tag>",'</textarea><img src=x onerror="window.__xss=1">']
        office=Office(self.store)
        for index,payload in enumerate(payloads):
            with self.subTest(payload=payload):
                label=str(index)+payload
                building=self.save('buildings',dict(name=label,floors=2,status='启用',notes=payload))
                dep=self.save('departments',dict(name=label,aliases=payload,category='临床',status='启用',notes=payload))
                person=self.save('people',dict(employee_no=label,name=label,category='医生',department=dep,
                    status='在职',title=payload,position=payload,notes=payload))
                ward=self.save('wards',dict(name=label,building=label,floor='1',count_mode='数量台账',status='启用',notes=payload))
                contact=self.save('contacts',dict(name=label,contact_name=payload,kind='公用',phone='00123',department=dep,status='启用',notes=payload))
                self.page.goto(self.base);expect(self.page.locator('#nav')).to_be_visible()
                self.page.locator('#global-search').fill(label)
                expect(self.page.locator('#global-results')).to_contain_text(label)
                self.clean_dom()
                for entity,identity in [('people',person),('departments',dep),('buildings',building),('wards',ward),('contacts',contact)]:
                    self.page.evaluate('args => detail(...args)',[entity,identity])
                    expect(self.page.locator('#record-history .history-item')).not_to_have_count(0)
                    expect(self.page.locator('#detail-content')).to_contain_text(payload)
                    fields={'people':{'name':label,'employee_no':label,'position':payload,'notes':payload},
                        'departments':{'name':label,'aliases':payload},'buildings':{'name':label},
                        'wards':{'name':label},'contacts':{'name':label,'notes':payload}}[entity]
                    for key,value in fields.items():
                        shown=self.page.evaluate("""args=>{const [entity,key]=args,label=schemas[entity].fields.find(f=>f.key===key).label;
                            const row=[...document.querySelectorAll('#detail-content .details>div')].find(e=>e.querySelector('dt')?.textContent===label);
                            return row?.querySelector('dd')?.textContent;}""",[entity,key])
                        self.assertEqual(shown,value,(entity,key))
                        field_label=self.page.evaluate('args=>schemas[args[0]].fields.find(f=>f.key===args[1]).label',[entity,key])
                        expect(self.page.locator('#record-history .history-item').first).to_contain_text(field_label+'：'+value)
                    self.clean_dom()
                    self.page.evaluate("() => document.querySelector('#detail').close()")
                    self.page.evaluate('args => openEditor(...args)',[entity,identity])
                    expect(self.page.locator('#editor')).to_be_visible()
                    values=self.page.locator('#edit-form input,#edit-form textarea,#edit-form select').evaluate_all('es=>es.map(e=>e.value)')
                    self.assertTrue(any(payload in v for v in values))
                    for key,value in fields.items():self.assertEqual(self.page.locator('#edit-form [name="'+key+'"]').input_value(),value)
                    self.clean_dom()
                    self.page.evaluate("() => {editorDirty=false;document.querySelector('#editor').close();}")
                result=office.change(dict(action='save',revision=office.read()['revision'],item=dict(kind='tasks',title=label,
                    date='2026-11-17',status='待处理',priority='中',owner=payload,dept=payload,content=payload)))
                item=next(r for r in result['items'] if r['title']==label)
                office.change(dict(action='note',revision=office.read()['revision'],id=item['id'],text=payload))
                office.change(dict(action='upload',revision=office.read()['revision'],id=item['id'],name='quoted"'+str(index)+'.txt',
                    note=payload,file=base64.b64encode(b'plain synthetic text').decode('ascii')))
                self.page.goto(self.base+'/#office/home')
                expect(self.page.locator('#office-list')).to_contain_text(label)
                self.page.locator('.office-task summary').filter(has_text=label).click()
                task=self.page.locator('.office-task').filter(has_text=label)
                expect(task.locator('.office-task-title')).to_contain_text(label)
                expect(task.locator('.office-task-title small')).to_have_text(payload)
                expect(task.locator('.office-content')).to_have_text(payload)
                expect(task.locator('.office-timeline li p')).to_have_text(payload)
                self.page.locator('#office-list [data-office-edit="'+item['id']+'"]').click()
                expect(self.page.locator('#office-form [name=content]')).to_have_value(payload)
                for key,value in [('title',label),('dept',payload),('content',payload)]:self.assertEqual(self.page.locator('#office-form [name="'+key+'"]').input_value(),value)
                self.clean_dom()
                self.page.locator('#office-form [data-office-files]').click()
                expect(self.page.locator('#office-file-list .office-file-row p')).to_have_text(payload)
                expect(self.page.locator('#office-file-list .office-file-row strong')).to_have_text('quoted"'+str(index)+'.txt')
                self.clean_dom()
                self.page.evaluate("() => document.querySelector('#utility').close()")
        before=self.store.view('2026-11-17')['revision']
        with self.assertRaises(ValidationError):self.save('departments',dict(name='x'*10001,category='临床',status='启用'))
        self.assertEqual(self.store.view('2026-11-17')['revision'],before)

    def test_import_previews_keep_user_text_literal(self):
        from medical_admin.excel import workbook
        payload='<img src=x onerror="window.__xss=1">'
        self.page.goto(self.base);expect(self.page.locator('#nav')).to_be_visible()
        self.page.wait_for_function("() => typeof state !== 'undefined' && Boolean(state.date)")
        self.page.evaluate('() => importDialog("departments")')
        raw=workbook('departments',[dict(name=payload,category='临床',status='启用',notes=payload)],{},'2026-11-17')
        self.page.locator('#import-file').set_input_files(dict(name='synthetic.xlsx',mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer=raw))
        self.page.locator('#import-preview').click()
        expect(self.page.locator('#import-result')).to_contain_text(payload)
        self.clean_dom()
        self.page.evaluate("() => document.querySelector('#utility').close()")
        self.page.goto(self.base+'/#data/exchange')
        self.page.locator('[data-office=import]').click()
        data={'version':1,'items':[dict(id='synthetic-import',kind='tasks',title=payload,date='2026-11-17',status='待处理',priority='中',content=payload,dept=payload)]}
        self.page.locator('#office-import-file').set_input_files(dict(name='synthetic.json',mimeType='application/json',buffer=json.dumps(data,ensure_ascii=False).encode('utf-8')))
        self.page.locator('#office-import-preview').click()
        expect(self.page.locator('#office-import-result')).to_contain_text(payload)
        self.clean_dom()
        self.assertEqual(self.store.view('2026-11-17')['revision'],0)

    def test_grade_digits_cssom_at_four_widths(self):
        self.save('people',dict(employee_no='synthetic',name='synthetic',category='医生',department='__unassigned__',status='在职',grade='正高'))
        self.page.goto(self.base);expect(self.page.locator('.cockpit-grade-stat')).to_have_count(5)
        self.page.evaluate("""() => {const p=state.data.people[0];state.data.people=Array.from({length:1234},(_,i)=>({...p,id:'synthetic-'+i}));departmentWorkspace.render();}""")
        for width in (1920,1440,1280,1024):
            self.page.set_viewport_size(dict(width=width,height=1080))
            button=self.page.locator('.cockpit-grade-stat').first
            self.assertEqual(button.evaluate("e=>e.style.getPropertyValue('--grade-digits')"),'4')
            self.assertTrue(button.evaluate('e=>e.scrollWidth<=e.clientWidth+1'))
            self.clean_dom()

    def test_restored_identifier_attributes_and_history_query(self):
        identity=self.save('contacts',dict(name='synthetic restored contact',kind='公用',phone='00123',status='启用',notes='synthetic'))
        legacy='legacy" data-xss-probe="yes&extra=1'
        parent=self.save('departments',dict(name='synthetic parent',category='临床',status='启用'))
        child=self.save('departments',dict(name='synthetic child',parent=parent,category='临床',status='启用'))
        legacy_dep='department"&synthetic'
        with self.store.connect() as c:
            c.execute('UPDATE versions SET id=?,batch=? WHERE id=?',(legacy,legacy,identity))
            c.execute('UPDATE versions SET id=? WHERE id=?',(legacy_dep,parent))
            row=json.loads(c.execute('SELECT payload FROM versions WHERE id=?',(child,)).fetchone()[0]);row['parent']=legacy_dep
            c.execute('UPDATE versions SET payload=? WHERE id=?',(json.dumps(row,ensure_ascii=False),child))
        backup=self.store.backup(Path(self.temp.name)/'synthetic-backups').read_bytes()
        body=json.dumps({'file':base64.b64encode(backup).decode('ascii')}).encode('utf-8')
        status,_,_=self.request('/api/restore','POST',body,{'Content-Type':'application/json','X-App-Token':self.server.token})
        self.assertEqual(status,200)
        self.page.goto(self.base+'/#contacts');expect(self.page.locator('#list-table')).to_contain_text('synthetic restored contact')
        self.clean_dom()
        with self.page.expect_response(lambda r:'/api/history?' in r.url) as response:
            self.page.evaluate('id=>detail("contacts",id)',legacy)
        self.assertEqual(parse_qs(urlsplit(response.value.url).query)['id'],[legacy])
        expect(self.page.locator('#record-history .history-item')).to_have_count(1)
        self.assertEqual(self.page.locator('[data-undo]').get_attribute('data-undo'),legacy)
        self.clean_dom()
        self.page.evaluate("() => document.querySelector('#detail').close()")
        with self.page.expect_request(lambda r:'/api/export?' in r.url) as request:
            with self.page.expect_download():self.page.locator('[data-action=export]').click()
        self.assertEqual(parse_qs(urlsplit(request.value.url).query)['ids'],[legacy])
        self.page.goto(self.base+'/#departments')
        expect(self.page.locator('[data-directory-toggle]')).not_to_have_count(0)
        next(b for b in self.page.locator('[data-directory-toggle]').all() if b.get_attribute('data-directory-toggle')==legacy_dep).click()
        self.clean_dom()
        self.page.goto(self.base+'/#dashboard')
        expect(self.page.locator('[data-cockpit-select]')).not_to_have_count(0)
        next(b for b in self.page.locator('[data-cockpit-select]').all() if b.get_attribute('data-cockpit-select')==legacy_dep).click()
        self.clean_dom()

if __name__=='__main__':unittest.main()
