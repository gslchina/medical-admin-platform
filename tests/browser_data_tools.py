"""Verification of local settings, correction and legacy intake on generated records."""
import json
import tempfile
from pathlib import Path
import unittest

from playwright.sync_api import expect
import browser_workflow as bw
from medical_admin.office import Office


class DataTools(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def start(self, tab='exchange'):
        self.page.locator('#nav [href="#data"]').click()
        expect(self.page.locator('.data-tabs button')).to_have_text(['导入导出','备份恢复','历史与纠错','系统设置'])
        if tab!='exchange':
            self.page.locator(f'.data-tabs [data-go="data/{tab}"]').click()

    def open_import(self, items):
        p = self.page
        p.locator('[data-office="import"]').click()
        expect(p.locator('#utility[open] #office-import-file')).to_be_visible()
        p.locator('#office-import-file').set_input_files(dict(name='synthetic.json',mimeType='application/json',
            buffer=json.dumps(dict(version=1,items=items),ensure_ascii=False).encode('utf-8')))
        p.locator('#office-import-preview').click()
        expect(p.locator('#office-import-result li').first).to_be_visible()

    def test_legacy_collections_mapping_receipts_repreview_and_audit(self):
        self.start()
        p = self.page
        row = dict(id='SRC-001',title='合成催收',kind='collections',status='进行中',
                   date='2026-11-01',priority='中',dept='旧名',received={'旧科':'2026-10-15T12:26:00'})
        self.open_import([row])
        output = p.locator('#office-import-result')
        expect(output).to_contain_text('已阻断')
        expect(output.locator('#office-import-confirm')).to_have_count(0)
        output.locator('summary').click()
        output.locator('[data-map=department]').select_option(self.a)
        for dept in (self.a,self.b):
            output.locator(f'[data-target][value="{dept}"]').check()
        output.locator('[data-receipt]').select_option(self.b)
        p.locator('#office-import-preview').click()
        expect(output.locator('#office-import-confirm')).to_be_visible()
        expect(output).to_contain_text('应报 2 科')
        output.locator('summary').click()
        output.locator('[data-receipt]').select_option(self.a)
        expect(output.locator('#office-import-confirm')).to_have_count(0)
        self.assertFalse(Office(self.store).read()['items'])
        p.locator('#office-import-preview').click()
        output.locator('#office-import-confirm').click()
        expect(output).to_contain_text('迁入时间')
        imported, = Office(self.store).read()['items']
        self.assertEqual(imported['received'],{self.a:'2026-10-15T12:26:00'})
        self.assertEqual(set(imported['targets']),{self.a,self.b})
        p.locator('#utility [data-close]').click()
        p.locator('.data-tabs [data-go="data/history"]').click()
        p.locator('[data-history-mode=audit]').click()
        expect(p.locator('#history-results')).to_contain_text('旧办公 JSON')
        expect(p.locator('#history-results')).to_contain_text('新增1')
        p.locator('[data-go="data/exchange"]').first.click()
        self.open_import([dict(row,department=self.a,title='冲突',received={},targets=[self.a])])
        expect(output).to_contain_text('本机记录不会被覆盖')
        expect(output.locator('#office-import-confirm')).to_have_count(0)

    def test_version_correction_opens_original_date_and_keeps_prior_versions(self):
        p = self.page
        self.start('history')
        p.locator('#history-entity').select_option('people')
        expect(p.locator('#history-results tbody tr')).to_have_count(2)
        p.locator('#history-results [data-revert=people]').last.click()
        expect(p.locator('#edit-title')).to_contain_text('历史版本纠错')
        self.assertEqual(p.evaluate('editorContext.effective'),self.old)
        self.assertEqual(p.evaluate('editorContext.id'),self.person)
        self.assertEqual(len(self.store.history('people',self.person)),2)

    def test_external_directory_copy_and_office_warning(self):
        p = self.page
        with tempfile.TemporaryDirectory() as external:
            self.start('settings')
            p.locator('#external-form [name=directory]').fill(external)
            p.once('dialog',lambda dialog: dialog.accept())
            p.locator('#external-form [type=submit]').click()
            expect(p.locator('#disable-external')).to_be_visible()
            copies = list(Path(external).glob('*.sqlite3'))
            self.assertEqual(len(copies),1)
            self.assertTrue(self.store.valid_backup(copies[0]))
            self.assertNotIn(external,p.evaluate('JSON.stringify([localStorage,sessionStorage])'))
            p.once('dialog',lambda dialog: dialog.accept())
            p.locator('#disable-external').click()
            expect(p.locator('#disable-external')).to_have_count(0)
            self.assertTrue(copies[0].is_file())
        settings = self.server.backup_manager.config
        info = json.loads(settings.read_text(encoding='utf-8'))
        info['local_at']='2001-01-01T12:00:00+08:00'
        settings.write_text(json.dumps(info),encoding='utf-8')
        for link in ('office','data'):
            p.locator(f'#nav [href="#{link}"]').click()
            expect(p.locator('.backup-warning')).to_contain_text('超过 3 天')

    def test_cancelling_restore_explains_technology_scope_before_upload(self):
        self.start('backups')
        p=self.page
        expect(p.locator('#content')).to_contain_text('医疗技术与授权')
        p.locator('[data-action=restore]').click()
        p.locator('#restore-file').set_input_files(dict(name='合成技术副本.sqlite3',
            mimeType='application/octet-stream',buffer=b'test-only'))
        requests=[]
        prompts=[]
        before=self.store.history()
        p.on('request',lambda req:requests.append(req.url) if req.url.endswith('/api/restore') else None)
        p.once('dialog',lambda dialog:(prompts.append(dialog.message),dialog.dismiss()))
        p.locator('#restore-confirm').click()
        expect(p.locator('#restore-confirm')).to_be_enabled()
        self.assertEqual(len(prompts),1)
        for name in ('医疗技术与授权','备份当前','替换全部','病区与床位','原档密码'):
            self.assertIn(name,prompts[0])
        self.assertEqual(requests,[])
        self.assertEqual(before,self.store.history())
