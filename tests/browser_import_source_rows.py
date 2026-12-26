"""Rejected previews must locate actual worksheet rows without allowing a write."""
import unittest

from playwright.sync_api import expect

import browser_excel_import_preview as excel


class ImportSourcesBrowser(unittest.TestCase):
    base = excel.ExcelImportBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    open, choose, preview, public = base.open, base.choose, base.preview, base.public
    headers = ['工号', '姓名', '手机号']

    def blocked(self, number='0001'):
        self.open('people')
        self.choose(self.headers, [number, '合成同名', '0011'], [], [number, '合成同名', '0022'],
                    title='人员', filename='合成同名科室人员清单' * 6 + '.xlsx')
        self.preview()

    def test_error_context_and_recheck_preserve_revision(self):
        before = self.store.current(self.now)
        self.page.set_viewport_size(dict(width=512, height=384))
        self.blocked()
        status = self.result.get_by_role('status')
        expect(status).to_contain_text('整批未写入')
        error = self.result.locator('.danger').first
        expect(error).to_contain_text('第 2、4 行')
        expect(error).to_contain_text('0001')
        expect(self.commit).to_have_count(0)
        expect(status).to_be_focused()
        for target in (status, error):
            expect(target).to_be_in_viewport(ratio=0.99)
            self.assertTrue(target.evaluate("""el => {
                const r = el.getBoundingClientRect();
                return el.contains(document.elementFromPoint(r.left + 4, r.bottom - 2));
            }"""))
        self.page.keyboard.press('Tab')
        expect(self.result.locator('.checklist')).to_be_focused()
        self.assertEqual(before, self.store.current(self.now))
        self.page.locator('#import-date').fill(self.recent)
        expect(self.result.locator('.danger')).to_have_count(0)
        self.choose(self.headers, ['0001', '合成同名', '0033'], title='人员')
        self.preview()
        expect(self.commit).to_be_enabled()
        expect(self.result).not_to_contain_text('2、4')
        self.assertEqual(before, self.store.current(self.now))
        self.commit.click()
        expect(self.dialog).not_to_be_visible()
        self.assertEqual(self.store.current(self.recent)['people'][self.person]['phone'], '0033')
