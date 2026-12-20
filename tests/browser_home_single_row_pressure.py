import unittest

import browser_workflow as bw
from playwright.sync_api import expect


class HomeSingleRowPressure(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def check_layout(self, rows):
        root = self.page.locator('.cockpit-secondary')
        expect(root.locator(':scope > section')).to_have_count(3)
        expect(root.locator('.bed-resource-table tbody tr')).to_have_count(rows)
        for width in (1920, 1440, 1280, 1024, 390):
            self.page.set_viewport_size(dict(width=width, height=1050))
            measurement = root.evaluate('''grid => {
                const insetSelectors = ['.grade-name', '.bed-resource-table th', '.cockpit-plans button > span:first-child'];
                const textBox = element => {
                    const range = document.createRange();
                    range.selectNodeContents(element);
                    return range.getBoundingClientRect();
                };
                const cards = [...grid.children].map((card, index) => {
                    const body = card.querySelector('.panel-body');
                    const rect = card.getBoundingClientRect();
                    return {
                        top: rect.top, bottom: rect.bottom, left: rect.left, right: rect.right, width: rect.width,
                        headingBottom: card.querySelector('.dashboard-card-header').getBoundingClientRect().bottom,
                        inset: textBox(card.querySelector(insetSelectors[index])).left - rect.left,
                        clearance: rect.bottom - body.lastElementChild.getBoundingClientRect().bottom,
                        scroll: [[card.scrollHeight, card.clientHeight], [body.scrollHeight, body.clientHeight],
                            [card.scrollWidth, card.clientWidth], [body.scrollWidth, body.clientWidth]]
                    };
                });
                const lastRows = [...grid.querySelectorAll('.bed-resource-table tbody tr:last-child')];
                const bedContentClearance = cards[1].bottom - Math.max(
                    ...lastRows.flatMap(row => [...row.cells].map(cell => textBox(cell).bottom))
                );
                return {cards, bedContentClearance, viewportFits: document.documentElement.scrollWidth <= innerWidth};
            }''')
            cards = measurement['cards']
            grade, beds, plans = cards
            with self.subTest(rows=rows, width=width):
                self.assertTrue(measurement['viewportFits'])
                self.assertLessEqual(self.spread(cards, 'inset'), 12, cards)
                if width > 1200:
                    for edge in ('top', 'bottom', 'headingBottom'):
                        self.assertLessEqual(self.spread(cards, edge), 1, cards)
                    gap = 20 if width >= 1650 else 16
                    self.assertAlmostEqual(beds['left'] - grade['right'], gap, delta=1)
                    self.assertAlmostEqual(plans['left'] - beds['right'], gap, delta=1)
                    self.assertGreater(beds['width'], grade['width'], cards)
                    if width > 1380:
                        self.assertGreater(grade['width'], plans['width'], cards)
                    else:
                        self.assertAlmostEqual(grade['width'], plans['width'], delta=1)
                elif width == 1024:
                    # A3 gives both bed columns a full row in a narrow desktop window.
                    for edge in ('top', 'bottom', 'headingBottom', 'width'):
                        self.assertLessEqual(self.spread([grade, plans], edge), 1, cards)
                    self.assertAlmostEqual(plans['left'] - grade['right'], 14, delta=1)
                    self.assertAlmostEqual(beds['left'], grade['left'], delta=1)
                    self.assertAlmostEqual(beds['right'], plans['right'], delta=1)
                    self.assertAlmostEqual(beds['top'] - grade['bottom'], 14, delta=1)
                else:
                    self.assertLessEqual(self.spread(cards, 'left'), 1, cards)
                    self.assertLessEqual(self.spread(cards, 'right'), 1, cards)
                    self.assertGreaterEqual(beds['top'], grade['bottom'], cards)
                    self.assertGreaterEqual(plans['top'], beds['bottom'], cards)
                for card in cards:
                    self.assertGreaterEqual(card['clearance'], 0, card)
                    self.assertLessEqual(card['clearance'], 40, card)
                    for scroll, client in card['scroll']:
                        self.assertLessEqual(scroll, client, card)
                self.assertGreaterEqual(measurement['bedContentClearance'], 0, measurement)
                self.assertLessEqual(measurement['bedContentClearance'], 40, measurement)

    @staticmethod
    def spread(cards, key):
        values = [card[key] for card in cards]
        return max(values) - min(values)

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
            self.check_layout(count)

    def test_one_or_two_bed_rows(self):
        self.verify_counts((1, 2))

    def test_fourteen_or_twenty_five_bed_rows(self):
        self.verify_counts((14, 25))
