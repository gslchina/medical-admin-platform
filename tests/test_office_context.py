from datetime import timedelta
import unittest
from urllib.error import HTTPError

import test_http
from medical_admin.schema import UNASSIGNED


class OfficeContext(unittest.TestCase):
    setUp = test_http.HttpWorkflow.setUp
    tearDown = test_http.HttpWorkflow.tearDown
    request = test_http.HttpWorkflow.request

    def test_current_office_context_includes_dated_rotation_owners(self):
        today = self.store.local_now().date()
        date = today.isoformat()
        future = (today + timedelta(days=2)).isoformat()
        office, clinic, tomorrow = self.store.apply([
            dict(entity='departments', effective=effective, data=dict(name=name, category=category, status='启用'))
            for name, category, effective in [('医务科', '职能', date), ('内科', '临床', date),
                                               ('未来科室', '职能', future)]
        ])['ids']
        direct, retired, rotating = self.store.apply([
            dict(entity='people', effective=date, data=dict(employee_no=number, name=name, category='医生',
                 department=department, status=status))
            for number, name, department, status in [('001', '合成经办', office, '退休返聘'),
                                                      ('002', '合成离退休', office, '退休'),
                                                      ('003', '合成轮转', UNASSIGNED, '在职')]
        ])['ids']
        self.store.apply([dict(entity='rotations', effective=date, data=dict(
            person=rotating, department=office, start=date, end=date, status='有效'))])
        try:
            context = self.request('/api/office/context')
        except HTTPError as error:
            self.fail(f'今日办公资料应可读取，HTTP {error.code}')
        self.assertCountEqual([row['id'] for row in context['departments']], [office, clinic])
        self.assertCountEqual(context['owners'], ['合成经办', '合成轮转'])
