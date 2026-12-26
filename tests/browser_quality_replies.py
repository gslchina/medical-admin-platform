"""Review only the current case and keep the disposition manual."""
import unittest

from playwright.sync_api import expect

import browser_quality as quality


class ReplyComparisonBrowser(unittest.TestCase):
    base = quality.QualityBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    click, fill, mark, start, shot = base.click, base.fill, base.mark, base.start, base.shot

    def prepare(self):
        self.start('blood', 'Q01，内科，第1次，归档')
        self.page.locator('.qcf-status').first.wait_for()
        self.mark()
        self.page.locator('.qcf-status').first.select_option('fail')
        self.page.locator('.qcf-note').first.fill('合成核查')
        self.click('提交本份送审')
        self.click('审阅本批')
        self.click('审阅')
        self.fill('审阅意见或整改要求', '合成要求')
        self.click('登记下发整改')
        self.tip = self.page.locator('[data-reply-comparison]')

    def reply(self, proof, cause='原因', measures='措施'):
        self.fill('原因分析', cause)
        self.fill('整改措施', measures)
        self.fill('落实及佐证位置', proof)
        expect(self.tip).to_have_count(0)
        self.click('登记回报，进入复核')
        expect(self.page.get_by_label('复核意见', exact=True)).to_have_value('')
        expect(self.page.get_by_role('button', name='复核通过并销号')).to_be_enabled()

    def redo(self, comment):
        self.fill('复核意见', comment)
        self.click('退回重新整改')
        expect(self.page.get_by_label('原因分析', exact=True)).to_be_visible()
        expect(self.tip).to_have_count(0)

    def test_receipt_does_not_mask_the_proof_after_saving_a_reply(self):
        self.prepare()
        page = self.page
        page.set_viewport_size(dict(width=512, height=384))
        for index, proof in enumerate(('合成索引甲', '合成索引乙', '合成索引乙')):
            self.reply(proof)
            receipt = page.locator('#quality-workspace [role=status]').filter(has_text='登记科室回报已保存')
            page.get_by_text('科室回报 · 医务科登记', exact=True).evaluate(
                "e=>e.scrollIntoView({block:'center'})")
            line = page.get_by_text('落实及佐证　' + proof, exact=True)
            self.assertTrue(line.evaluate("""e => {
                const text = document.createRange();
                text.selectNodeContents(e);
                const toast = document.querySelector('#toast').getBoundingClientRect();
                return [...text.getClientRects()].every(r =>
                    r.bottom <= innerHeight && r.top >= document.querySelector('.topbar').getBoundingClientRect().bottom &&
                    (r.bottom <= toast.top || r.top >= toast.bottom || r.right <= toast.left || r.left >= toast.right));
            }"""))
            expect(receipt).to_have_count(1)
            expect(page.locator('#toast')).to_be_hidden()
            if index < 2:
                self.redo('请补充材料')
                expect(receipt).to_have_count(0)
        self.fill('复核意见', '核对无误')
        self.click('复核通过并销号')
        expect(receipt).to_have_count(0)
        expect(page.locator('#toast')).to_have_text('核验销号已保存')

    def test_incomplete_comparison_never_says_unchanged(self):
        self.prepare()
        self.reply('合成索引甲')
        self.redo('补充证据')
        # Keep the real reply and its controls. Simulate an unavailable prior snapshot.
        def incomplete(route):
            if route.request.post_data_json.get('action') != 'detail':
                route.continue_()
                return
            response = route.fetch()
            data = response.json()
            data['replyComparison'] = dict(status='unavailable', changed=[])
            route.fulfill(response=response, json=data)

        self.page.route('**/api/quality', incomplete)
        self.reply('合成索引乙')
        expect(self.tip).to_have_text('无法与上次回报比较。仍需医务科复核。')
        expect(self.page.locator('#quality-workspace')).to_contain_text('落实及佐证　合成索引乙')
        expect(self.page.get_by_role('button', name='退回重新整改')).to_be_enabled()

    def test_only_changed_fields_same_and_manual_close(self):
        self.prepare()
        self.reply('合成索引甲')
        expect(self.tip).to_have_text('首次回报。仍需医务科复核。')
        self.redo('仅补充材料 <b>核对</b>')
        self.reply('合成索引乙')
        facts = self.page.locator('#quality-workspace')
        expect(facts).to_contain_text('上次退回意见　仅补充材料 <b>核对</b>')
        expect(facts).not_to_contain_text('合成索引甲')
        expect(self.tip).to_have_text('较上次仅“落实及佐证位置”有变化。仍需医务科复核。')
        self.redo('再核位置')
        self.reply('合成索引乙')
        expect(self.tip).to_have_text('三项回报内容与上次相同。仍需医务科复核。')
        self.redo('核对原因与措施')
        self.reply('合成索引乙', '新原因', '新措施')
        expect(self.tip).to_have_text('较上次有变化的项目为原因分析、整改措施。仍需医务科复核。')
        self.fill('复核意见', '合成复核意见')
        self.click('复核通过并销号')
        expect(self.tip).to_have_count(0)
        expect(self.page.get_by_label('复核意见', exact=True)).to_have_count(0)
