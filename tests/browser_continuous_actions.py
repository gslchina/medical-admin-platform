"""A shared utility dialog must only wait for its own work."""
import unittest

from playwright.sync_api import expect

import browser_excel_import_preview as excel
import browser_overdue_plan as plan


class ContinuousPlan(unittest.TestCase):
    base = plan.OverduePlan
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    day, person_row, away = base.day, base.person_row, base.away
    seed, start, row, preview = base.seed, base.start, base.row, base.preview

    def test_pending_count_does_not_block_another_check_or_duplicate_the_save(self):
        self.seed(True)
        p = self.page
        self.start(self.second)
        confirm = self.preview()
        writes, counts = [], []
        p.on('request', lambda req: writes.append(req.method) if req.url.endswith('/api/save') else None)
        p.route('**/api/quality/overview', counts.append, times=1)
        with p.expect_request('**/api/quality/overview'):
            confirm.evaluate('b=>{b.click();b.click()}')
        button = p.locator(f'[data-plan-check="{self.first}"]')
        expect(button).to_be_visible()
        self.assertEqual(len(counts), 1)
        try:
            button.press('Enter')
            expect(p.locator('[data-plan-mode=returned]')).to_be_focused()
            expect(p.locator('#utility-content')).to_contain_text('进修')
        finally:
            counts[0].fulfill(status=503, json={'error': '合成计数失败'})
        expect(p.locator('#quality-home')).to_have_attribute('title', '暂时无法读取待办数，点击进入病历质控重试')
        expect(p.locator('[data-plan-mode=returned]')).to_be_focused()
        p.keyboard.press('Escape')
        expect(button).to_be_focused()
        self.assertEqual(writes, ['POST'])
        self.assertEqual(self.row(self.second)['returned'], self.now)
        self.assertFalse(self.row(self.first)['returned'])


class ContinuousImport(unittest.TestCase):
    base = excel.ExcelImportBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    open, choose, preview, public = base.open, base.choose, base.preview, base.public

    def test_previous_close_during_new_file_read_does_not_cancel_preview(self):
        p = self.page
        self.open()
        self.choose(self.public, ['合成甲', '公用', '0012', '启用'])
        self.preview()
        expect(self.commit).to_be_enabled()
        p.once('dialog', lambda d: d.accept())
        p.keyboard.press('Escape')
        expect(self.dialog).not_to_be_visible()
        self.open()
        self.choose(self.public, ['合成乙', '公用', '0013', '启用'])
        before = self.store.current(self.now)
        # Deliver the queued close between the second click and FileReader.onload.
        self.check.evaluate("""b=>{
            b.click();
            b.closest('dialog').dispatchEvent(new Event('close'));
        }""")
        expect(self.commit).to_be_enabled()
        expect(self.result).to_contain_text('合成乙')
        expect(self.result).not_to_contain_text('合成甲')
        self.assertEqual(before, self.store.current(self.now))
        writes = []
        p.on('request', lambda req: writes.append(req.method) if req.url.endswith('/api/save') else None)
        self.commit.evaluate('b=>{b.click();b.click()}')
        expect(self.dialog).not_to_be_visible()
        self.assertEqual(writes, ['POST'])
        self.assertEqual(len(self.store.current(self.now)['contacts']), len(before['contacts']) + 1)

    def test_failed_preview_can_be_retried_but_replacing_the_file_invalidates_it(self):
        self.open()
        self.choose(self.public, ['合成预检', '公用', '0012', '启用'])
        before = self.store.current(self.now)
        self.page.route('**/api/import/preview',
                        lambda route: route.fulfill(status=503, json={'error': '合成读取失败'}), times=1)
        self.preview(503)
        expect(self.result.get_by_role('alert')).to_have_text('合成读取失败')
        expect(self.commit).to_have_count(0)
        self.preview()
        expect(self.commit).to_be_enabled()
        self.choose(self.public, ['合成替换', '公用', '0013', '启用'])
        expect(self.commit).to_have_count(0)
        self.assertEqual(before, self.store.current(self.now))
