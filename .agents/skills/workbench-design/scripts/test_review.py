"""Focused tests for the design helper. No business application or external requests."""
import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from PIL import Image
from playwright.sync_api import sync_playwright

import review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = dict(css=[512, 384], dpr=2, zoom=2, scale=1, overflow=0, visible=True,
                          active=['dashboard'], metrics=5, split=False, fourDigits=True)

    def test_issues(self):
        def problems(**changes):
            return review.issues('dashboard', (1024, 768), 2, self.state | changes, True)

        self.assertFalse(problems())
        for key, wrong in dict(css=[1024, 768], dpr=1, zoom=1, scale=2, overflow=2, active=[],
                               visible=False, metrics=4, split=True, fourDigits=False).items():
            with self.subTest(key=key):
                self.assertTrue(problems(**{key: wrong}))

    def test_pair_requires_matching_inputs_and_intact_images(self):
        name = 'workbench-design-abcd1234'
        baseline = self.root / name
        baseline.mkdir()
        rows = [dict(key='dashboard-1024-200', full=False, state=self.state)]
        config = dict(stress=True)
        filename = rows[0]['key'] + '.png'
        data = b'test image'
        manifest = dict(complete=True, config=config, rows=rows,
                        images={filename: review.sha256(data).hexdigest()})
        (baseline / 'report.json').write_text(json.dumps(manifest), encoding='utf-8')
        (baseline / filename).write_bytes(data)
        self.assertEqual(review.previous(self.root, name, config, rows), rows)
        with self.assertRaises(ValueError):
            review.previous(self.root, '../' + name, config, rows)
        with self.assertRaises(ValueError):
            review.previous(self.root, name, dict(stress=False), rows)
        with self.assertRaises(ValueError):
            review.previous(self.root, name, config, [])
        (baseline / filename).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            review.previous(self.root, name, config, rows)

    def test_live_zoom_overflow_and_last_pixel(self):
        prefs = self.root / 'Default' / 'Preferences'
        prefs.parent.mkdir()
        prefs.write_text(json.dumps({'partition': {'default_zoom_level': {'x': math.log(2, 1.2)}}}),
                         encoding='utf-8')
        html = """<!doctype html><body style="margin:0;height:1280px">
        <div class="workspace-stats"><div class="metric-content"><strong>1000<small>人</small></strong></div></div>
        <div style="position:absolute;right:0;top:1260px;width:20px;height:20px;background:blue"></div>"""
        with sync_playwright() as pw, pw.chromium.launch_persistent_context(
            self.root, headless=True, executable_path=os.environ.get('CHROMIUM_PATH'),
            viewport=dict(width=1024, height=768), service_workers='block'
        ) as ctx:
            ctx.route('**/*', lambda route: route.fulfill(content_type='text/html', body=html))
            page = ctx.pages[0]
            page.goto('http://review.invalid/')
            state = page.evaluate(review.PROBE, '.workspace-stats')
            self.assertTrue(state['visible'])
            self.assertFalse(state['split'])
            self.assertTrue(state['fourDigits'])
            self.assertEqual(state['overflow'], 0)
            self.assertEqual(state['css'], [512, 384])
            self.assertTrue(review.screenshots(page, ctx.new_cdp_session(page), self.root, 'sample',
                                               (1024, 768), state))
            self.assertEqual(state['zoom'], 2)
            with Image.open(self.root / 'sample-full.png') as image:
                self.assertEqual(image.size, (1024, 2560))
                self.assertEqual(image.getpixel((1023, 2559))[:3], (0, 0, 255))
            page.add_style_tag(content='body { width: 610px } small { display:block }')
            broken = page.evaluate(review.PROBE, '.workspace-stats')
            self.assertEqual(broken['overflow'], 98)
            self.assertTrue(broken['split'])
            page.add_style_tag(content='@media(max-width: 600px) { .workspace-stats { display:none } }')
            self.assertFalse(page.evaluate(review.PROBE, '.workspace-stats')['visible'])
            page.set_content('<h2 id="workspace-title">合成科室<br>标题</h2>')
            wrapped = page.evaluate(review.PROBE, 'h2')
            self.assertIn('2 行', wrapped['hints'][0])
            self.assertFalse(review.issues('styleguide', (1024, 768), 2, dict(wrapped, zoom=2), False))


if __name__ == '__main__':
    unittest.main()
