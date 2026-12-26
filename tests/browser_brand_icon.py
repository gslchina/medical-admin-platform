"""Both offline shells must supply a self-contained, decodable tab icon."""
import unittest

import browser_workflow as workflow


class BrandIcon(unittest.TestCase):
    base = workflow.WorkflowBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save

    def test_login_and_workbench_share_the_offline_icon(self):
        login = self.browser.new_page()
        self.addCleanup(login.close)
        icons = []
        for page in (login, self.page):
            failures = []
            page.on('response', lambda r: failures.append(r.status) if r.status >= 400 else None)
            page.goto(self.url)
            icon = page.locator('link[rel="icon"]')
            self.assertEqual(icon.count(), 1)
            href = icon.get_attribute('href')
            self.assertTrue(href.startswith('data:image/svg+xml,'))
            self.assertTrue(icon.evaluate("""async link => {
                const image = new Image();
                image.src = link.href;
                await image.decode();
                return image.naturalWidth > 0 && image.naturalHeight > 0;
            }"""))
            self.assertFalse(failures)
            icons.append(href)
        self.assertEqual(icons[0], icons[1])
