"""The dashboard and Excel must classify every stored grade by the same rule."""
import unittest

import browser_workflow as bw
from medical_admin.metrics import grade_bucket


class GradeContract(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def test_browser_and_python_classify_the_same_values(self):
        cases = [
            ('正高', '正高'), ('副高', '副高'), ('中级', '中级'),
            ('初级', '初级'), ('未定级', '未定级'), ('', '待补充'),
            (None, '待补充'), ('待补充', '待补充'), ('正高 ', '待补充'),
            ('主任医师', '待补充'), ('正高　', '待补充'), ('Ａ级', '待补充'),
        ]
        values = [value for value, _ in cases]
        actual = self.page.evaluate('(values) => values.map(gradeBucket)', values)
        for (value, expected), browser_value in zip(cases, actual, strict=True):
            with self.subTest(value=value):
                self.assertEqual(browser_value, expected)
                self.assertEqual(grade_bucket(value), browser_value)
