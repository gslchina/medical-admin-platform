"""Whole-application CSP tour; reuses immutable workflow cases without editing them."""
import io
import json
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'tools')]
from browser_workflow import WorkflowBrowser
from browser_office import OfficeBrowser
from browser_attachments import AttachmentBrowser
from browser_web_security import WebSecurityBrowser
from browser_output_security import OutputSecurity
from csp_audit import CSPAudit
from security_headers import security_headers
from medical_admin.server import TARGET_CSP
from medical_admin.office import Office
from test_web_security import minimal_pdf,minimal_jpeg
from playwright.sync_api import Browser,Page,Locator,expect
import base64

class CSPTour(unittest.TestCase):
    def test_whole_application(self):
        audit=CSPAudit();coverage=[]
        output=ROOT/'tools/.cache/phase0/tour';output.mkdir(parents=True,exist_ok=True)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        class Extra(WorkflowBrowser):
            def test_routes_crud_previews_and_restore(self):
                self.page.set_default_timeout(10000)
                routes=['dashboard','departments','departments/list','departments/active','rotations','rotations/current','data/people/active','data/people/on-duty','contacts','office/home','office/collections','office/calendar',
                    'beds/beds','beds/wards','beds/allocations','beds/summary',
                    *['data/'+x for x in ['buildings','departments','people','activities','exchange','backups']]]
                for route in routes:
                    self.page.goto(self.url+'/#'+route)
                    selector=('.workspace-stats' if route=='dashboard' else '#department-directory' if route=='departments' else '#office-calendar' if route.startswith('office/') else '#bed-summary' if route=='beds/summary' else '.settings-grid' if route in ('data/exchange','data/backups') else '#list-table')
                    expect(self.page.locator(selector)).to_be_visible()
                    self.assertEqual(self.page.evaluate('() => page'),'data' if route.startswith('data/') else route.split('/')[0])
                    coverage.append('route:'+route)
                for action in ['generateBeds','copyRotations','rotationMonth']:
                    self.page.evaluate('name=>window[name]()',action)
                    expect(self.page.locator('#utility')).to_be_visible()
                    self.page.locator('#utility [data-close]').click();coverage.append('dialog:'+action)
                self.save('buildings',dict(name='tour building',floors=2,status='启用'),self.old)
                self.page.reload();expect(self.page.locator('#nav')).to_be_visible()
                self.page.evaluate('() => refresh()')
                records=[('departments',dict(name='tour department',category='临床',status='启用')),
                    ('people',dict(employee_no='tour001',name='tour person',category='医生',department=self.a,status='在职')),
                    ('wards',dict(name='tour ward',building='tour building',floor='1层',count_mode='数量台账',status='启用')),
                    ('contacts',dict(name='tour contact',kind='公用',phone='00123',status='启用'))]
                for entity,fields in records:
                    self.page.evaluate('k=>openEditor(k)',entity)
                    expect(self.page.locator('#editor')).to_be_visible()
                    for key,value in fields.items():
                        field=self.page.locator('#editor [name="'+key+'"]')
                        if field.evaluate('e=>e.tagName')=='SELECT':field.select_option(label=value) if key=='building' else field.select_option(value)
                        else:field.fill(value)
                    self.submit()
                    identity=next(k for k,v in self.store.current(self.now)[entity].items() if v['name']==fields['name'])
                    self.page.evaluate('args=>openEditor(...args)',[entity,identity])
                    self.field('name').fill(fields['name']+' edited');self.submit()
                    coverage.append('create/edit:'+entity)
                self.page.goto(self.url+'/#data/backups')
                # Real browser download and restore of the same synthetic backup.
                with self.page.expect_download() as download:self.page.locator('[data-action=backup]').click()
                backup=Path(self.temp.name)/'tour-backup.sqlite3';download.value.save_as(backup)
                self.page.locator('[data-action=restore]').click()
                self.page.locator('#restore-file').set_input_files(backup)
                self.page.once('dialog',lambda d:d.accept())
                with self.page.expect_response(lambda r:'/api/restore' in r.url) as restored:
                    self.page.locator('#restore-confirm').click()
                self.assertEqual(restored.value.status,200)
                expect(self.page.locator('#nav')).to_be_visible();coverage.append('backup download/restore')
                ledger=Office(self.store)
                item=ledger.change(dict(action='save',revision=ledger.read()['revision'],item=dict(kind='tasks',title='tour previews',date=self.now,status='待处理',priority='中')))['items'][0]
                for name,body,mime in [('tour.pdf',minimal_pdf(),'application/pdf'),('tour.jpg',minimal_jpeg(),'image/jpeg'),('tour.txt',b'synthetic inline text','text/plain')]:
                    result=ledger.change(dict(action='upload',revision=ledger.read()['revision'],id=item['id'],name=name,file=base64.b64encode(body).decode('ascii')))
                    file=next(f for f in result['files'] if f['name']==name)
                    # New page in the already instrumented context; real top-level document response.
                    audit.scenario=self.id()+' / top-level '+name
                    preview_url=self.url+'/api/office/file?id='+file['id']+'&view=1'
                    audit.documents[preview_url]=dict(attachmentName=name,attachmentExtension=Path(name).suffix)
                    preview=self.context.new_page();response=preview.goto(preview_url)
                    headers=security_headers(response)
                    self.assertEqual(response.status,200);self.assertEqual(headers['content-security-policy'],TARGET_CSP)
                    self.assertNotIn('content-security-policy-report-only',headers)
                    self.assertTrue(headers['content-type'].startswith(mime))
                    if name.endswith('.txt'):expect(preview.locator('body')).to_contain_text('synthetic inline text')
                    if name.endswith('.jpg'):self.assertTrue(preview.locator('img').evaluate('async e=>{await e.decode();return e.naturalWidth===1}'))
                    preview.wait_for_timeout(100);preview.close();coverage.append('top-level/new-page:'+mime)
                response=self.page.goto(self.url+'/not-found');self.assertEqual(response.status,404)
                self.assertEqual(security_headers(response)['content-security-policy'],TARGET_CSP)
                coverage.append('404 error')
        selected=[(WorkflowBrowser,[
            'test_top_navigation_and_account_menu_work_on_desktop_and_mobile',
            'test_quick_contact_compact_three_fields_and_copy',
            'test_cockpit_charts_switch_select_and_keep_both_searches',
            'test_department_workspace_switches_sections_and_restores_bed_tab',
            'test_edit_confirmation_dialog_return_escape_and_save',
            'test_backdrop_dirty_editor_cancel_then_discard',
            'test_edit_confirmation_conflict_returns_to_form',
            'test_person_change_director_retirement_refused_without_writes',
            'test_filtered_export_matches_visible_people_and_contacts',
            'test_manual_maintenance_exchange_and_dated_confirmation',
            'test_off_duty_and_rotation_dialogs_share_person_row_layout',
            'test_leader_review_requires_confirmation_and_does_not_auto_assign_deputy',
            'test_bulk_transfer_rebases_at_effective_date']),
            (OfficeBrowser,['test_receipt_undo_phone_timeline_and_calendar','test_create_internal_collection_and_combined_items']),
            (AttachmentBrowser,['test_task_versions_download_delete_and_department_materials','test_failed_file_preserves_earlier_upload_and_backup_download']),
            (OutputSecurity,['test_import_previews_keep_user_text_literal']),
            (WebSecurityBrowser,['test_native_pdf_preview_download_and_auth_under_target_csp','test_real_chrome_origin_under_both_referrer_policies']),
            (Extra,['test_routes_crud_previews_and_restore'])]
        suite=unittest.TestSuite(cls(name) for cls,names in selected for name in names)
        original_context=Browser.new_context
        def context(browser,*a,**kw):return audit.attach(original_context(browser,*a,**kw))
        def screenshot(original):
            def call(obj,*a,**kw):
                if 'path' in kw:kw['path']=str(output/Path(kw['path']).name)
                return original(obj,*a,**kw)
            return call
        log=io.StringIO()
        class Result(unittest.TextTestResult):
            def startTest(self,test):audit.scenario=test.id();super().startTest(test)
            def addSuccess(self,test):coverage.append(test.id());super().addSuccess(test)
        try:
            with patch.object(Browser,'new_context',context),patch.object(Page,'screenshot',screenshot(Page.screenshot)),patch.object(Locator,'screenshot',screenshot(Locator.screenshot)):
                result=unittest.TextTestRunner(stream=log,verbosity=2,failfast=True,resultclass=Result).run(suite)
        finally:
            archive=audit.write(output)
            (output/(stamp+'-coverage.json')).write_text(json.dumps(dict(coverage=coverage,csp=archive),ensure_ascii=False,indent=2),encoding='utf-8')
            (output/(stamp+'.log')).write_text(log.getvalue(),encoding='utf-8')
        self.assertTrue(result.wasSuccessful(),log.getvalue())
        self.assertEqual(archive['applicationCount'],0,json.dumps(audit.events,ensure_ascii=False))
        print('CSP TOUR',len(coverage),'covered steps;',archive,flush=True)

if __name__=='__main__':unittest.main()
