import unittest

import browser_workflow as bw
from playwright.sync_api import expect


class HomeBedPressure(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def check_layout(self, widths):
        panels = self.page.locator('.cockpit-secondary > section')
        expect(panels).to_have_count(3)
        for width in widths:
            self.page.set_viewport_size(dict(width=width, height=1050))
            cards = panels.evaluate_all('''cards => cards.map((card, index) => {
                const body = card.querySelector(':scope > .panel-body');
                const selector = ['.grade-name', '.bed-resource-table th', '.cockpit-plans strong'][index];
                const range = document.createRange();
                range.selectNodeContents(card.querySelector(selector));
                const rect = card.getBoundingClientRect();
                return {
                    inset: range.getBoundingClientRect().left - rect.left,
                    clearance: rect.bottom - body.lastElementChild.getBoundingClientRect().bottom,
                    card: [card.scrollHeight, card.clientHeight],
                    body: [body.scrollHeight, body.clientHeight],
                    bodyWidth: [body.scrollWidth, body.clientWidth]
                };
            })''')
            with self.subTest(width=width):
                self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                insets = [card['inset'] for card in cards]
                self.assertLessEqual(max(insets) - min(insets), 12, insets)
                for card in cards:
                    self.assertGreaterEqual(card['clearance'], 0, card)
                    self.assertLessEqual(card['clearance'], 40, card)
                    for key in ('card', 'body', 'bodyWidth'):
                        scroll, client = card[key]
                        self.assertLessEqual(scroll, client, card)

    def verify_counts(self, counts):
        self.save('buildings', dict(name='合成测量楼', floors=1, status='启用'), self.old)
        ward = self.save('wards', dict(name='合成测量病区', building='合成测量楼', floor='1',
            count_mode='数量台账', status='启用'), self.old)
        departments = [self.a, self.b]
        for index in range(3, max(counts) + 1):
            departments.append(self.save('departments', dict(name=f'合成科室{index:02d}',
                category='临床', status='启用'), self.old))
        previous = 0
        for count in counts:
            for index in range(previous, count):
                self.save('allocations', dict(ward=ward, department=departments[index], count=index+1), self.old)
            previous = count
            self.page.reload()
            expect(self.page.locator('.bed-resource-columns tbody tr')).to_have_count(count)
            with self.subTest(rows=count):
                self.check_layout((1920, 1440, 1280, 1024, 390))

    def test_one_or_two_bed_rows(self):
        self.verify_counts((1, 2))

    def test_fourteen_or_twenty_five_bed_rows(self):
        self.verify_counts((14, 25))
