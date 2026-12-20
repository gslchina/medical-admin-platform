"""Exercise explicit sending, streaming, interruptions and offline editing on loopback."""
import json
import unittest
from zipfile import ZipFile

from playwright.sync_api import expect
import browser_workflow as bw
import test_brief as fake


class BriefBrowser(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def open(self, target=None, check=False):
        p=self.page
        _,other=fake.seed_brief(self.store)
        if target:
            p.locator('#nav [href="#data"]').click()
            p.locator('.data-tabs [data-go="data/settings"]').click()
            form=p.locator('#brief-settings-form')
            for field,value in {'base':target.base,'key':fake.KEY,'model':'local-test:v1'}.items():
                form.locator(f'[name={field}]').fill(value)
            form.locator('[type=submit]').click()
            expect(form.locator('#brief-test')).to_be_enabled()
            expect(form.locator('[name=key]')).to_have_value('')
            self.assertNotIn(fake.KEY,p.content())
            self.assertEqual(target.calls,[])
            if check:
                p.once('dialog',lambda d:d.accept())
                form.locator('#brief-test').click()
                expect(form.locator('[role=status]')).to_have_text('连接成功。')
                self.assertEqual(target.calls[0][1]['messages'],[dict(role='user',content=fake.FIXED_CHECK)])
            p.locator('#brief-settings [data-go="office/brief"]').click()
        else:
            p.locator('#nav [href="#office"]').click()
            p.locator('[data-office-tab=brief]').click()
        expect(p.locator('[data-report-item]')).to_have_count(3)
        p.locator(f'[data-report-item="{other}"]').uncheck()
        p.locator('[data-ai-preview]').click()

    def test_selection_preview_and_confirmed_stream_edit_and_export(self):
        p=self.page
        with fake.provider() as target:
            self.open(target,check=True)
            preview=p.locator('#utility[open] .brief-preview')
            expect(preview).to_contain_text('资料核对')
            self.assertEqual(len(target.calls),1)
            for term in ['合成甲科','13800000000','合成经办人','会诊','培训','通知发布','内部材料','禁止发送正文']:
                self.assertNotIn(term,preview.inner_text())
            p.locator('#ai-cancel').click()
            expect(preview).to_have_count(0)
            self.assertEqual(len(target.calls),1)
            p.locator('[data-ai-preview]').click()
            p.locator('#ai-approve').click()
            editor=p.locator('#brief-editor')
            expect(editor).to_have_value('合成简报\n进度已核对')
            self.assertEqual(len(target.calls),2)
            sent=json.loads(target.calls[1][1]['messages'][1]['content'])
            self.assertEqual([r['标题'] for r in sent],['资料核对'])
            expect(p.locator('[data-ai-preview]')).to_be_disabled()
            editor.fill('合成简报\n人工复核无误')
            for fmt in ('md','docx'):
                with p.expect_download() as download:
                    p.locator(f'[data-brief={fmt}]').click()
                path=download.value.path()
                if fmt=='md':
                    text=path.read_text(encoding='utf-8')
                else:
                    with ZipFile(path) as zipped:
                        text=zipped.read('word/document.xml').decode('utf-8')
                self.assertIn('人工复核无误',text)
                self.assertNotIn(fake.KEY,text)
            self.assertEqual(len(target.calls),2)

    def test_unconfigured_local_draft_does_not_depend_on_provider(self):
        p=self.page
        self.open()
        expect(p.locator('[data-ai-message]')).to_contain_text('未设置接口')
        p.locator('[data-local-outline]').click()
        expect(p.locator('#brief-editor')).to_be_editable()
        self.assertIn('资料核对',p.locator('#brief-editor').input_value())
        self.assertNotIn('通知发布',p.locator('#brief-editor').input_value())
        self.assertFalse(self.server.brief.path.exists())

    def test_partial_response_does_not_replace_draft(self):
        p=self.page
        with fake.provider() as target:
            target.mode='partial'
            self.open(target)
            p.locator('#ai-approve').click()
            expect(p.locator('#ai-progress')).to_contain_text('返回本地大纲')
            expect(p.locator('#ai-approve')).to_be_hidden()
            p.locator('#ai-cancel').click()
            expect(p.locator('#brief-editor')).to_have_count(0)
            expect(p.locator('.office-report-draft')).to_contain_text('合成甲科')
            self.assertEqual(len(target.calls),1)

    def test_stream_can_be_dismissed_without_applying_partial_text(self):
        p=self.page
        with fake.provider() as target:
            target.mode='paused'
            self.open(target)
            p.locator('#ai-approve').click()
            expect(p.locator('#ai-progress')).to_contain_text('合成简报')
            p.locator('#ai-cancel').click()
            expect(p.locator('#utility')).not_to_be_visible()
            p.locator('[data-local-outline]').click()
            target.resume.set()
            expect(p.locator('#brief-editor')).to_be_editable()
            self.assertIn('合成甲科',p.locator('#brief-editor').input_value())
            self.assertEqual(len(target.calls),1)
