"""Office can identify a course without loading its roster or results."""
import unittest

import test_http
from medical_admin.office import Training


class TrainingChoiceContext(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def test_sources_are_explicit_even_if_creation_and_start_share_the_day(self):
        today = self.store.local_now().date().isoformat()
        departments = self.store.apply([
            dict(entity='departments', effective=today, data=dict(name=name, category='临床', status='启用'))
            for name in ('甲科', '乙科')])['ids']
        training = Training(self.store)
        expected = []
        for department, start in zip(departments, (today, '')):
            result = training.change(dict(action='task', revision=training.read()['revision'],
                entry=dict(title='同题培训', department=department, start=start, owner='合成承办人')))
            expected.append(dict(id=result['id'], title='同题培训', department=department, date=today,
                                 date_source='start' if start else 'created'))
        before = training.read()
        self.assertCountEqual(self.request('/api/office/context')['training'], expected)
        self.assertEqual(training.read(), before)
