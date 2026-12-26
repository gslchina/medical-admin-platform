"""One disposable workbench covering module admission, read-only counts and restore."""
import base64
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.error import HTTPError
import unittest

import test_http
import test_quality
from medical_admin.db import ValidationError
from medical_admin.office import Consultations, Training
from medical_admin.quality import Quality
from medical_admin.technology import Technology


class ModuleIntegration(unittest.TestCase):
    request = test_http.HttpWorkflow.request
    tearDown = test_http.HttpWorkflow.tearDown

    def setUp(self):
        test_http.HttpWorkflow.setUp(self)
        self.store._clock = lambda: datetime(2026, 12, 18, 9, tzinfo=timezone(timedelta(hours=8)))
        self.store._offset = lambda _: timedelta(hours=8)

    def test_module_entry_points_and_public_assets(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        routes = self.request('/api/bootstrap')['workspaces']
        self.assertEqual(routes, {'quality': '/quality.js', 'technology': '/technology.js',
                                  'data': '/data-tools.js'})
        for name in ('workspaces.js', 'quality.js', 'quality-ui.js', 'quality-dispatch.js',
                     'technology.js', 'data-tools.js', 'workspaces.css', 'quality.css'):
            self.assertEqual(self.request('/' + name), (root / 'medical_admin/static' / name).read_bytes())
        for ext in ('css', 'js'):
            self.assertEqual(self.request('/quality-forms.' + ext),
                             (root / f'qc_portal/static/forms.{ext}').read_bytes())
        self.assertEqual(self.request('/theme.css'), self.request('/style.css'))
        for name in ('/index.html', '/forms.js', '/jiangsu.json', '/qc_portal/static/app.js', '/modules.py'):
            with self.subTest(name=name), self.assertRaises(HTTPError) as error:
                self.request(name)
            with error.exception as response:
                self.assertEqual(response.code, 404)

    def test_module_versions_labels_and_hooks_are_complete(self):
        from medical_admin.migrations import business_modules
        registered = business_modules()
        self.assertEqual([m.kind for m in registered], ['training', 'consultations', 'technology', 'quality'])
        self.assertEqual([m.label for m in registered], ['培训', '会诊', '医疗技术与授权', '病历质控'])
        for module in registered:
            self.assertTrue(callable(module.version) and callable(module.restore) and callable(module.validate))
        self.assertEqual(self.request('/api/bootstrap')['backupModules'], [m.label for m in registered])

    def test_overview_get_is_authenticated_read_only_and_compatible(self):
        path = '/api/quality/overview'
        before = self.store.history()
        with patch('medical_admin.backup.BackupManager.ensure_daily') as daily:
            data = self.request(path)
            self.assertEqual(data, dict(pending=0, check=0, review=0, rectify=0, verify=0))
            self.assertEqual(data, self.request('/api/quality', dict(action='overview')))
            daily.assert_not_called()
        self.assertEqual(self.store.history(), before)
        self.cookies.clear()
        with self.assertRaises(HTTPError) as caught:
            self.request(path)
        with caught.exception as response:
            self.assertEqual(response.code, 401)

    def populate(self):
        deps, staff = test_quality.seed(self.store)
        tr = Training(self.store)
        tr.change(dict(action='task', revision=tr.read()['revision'],
                       entry=dict(title='合成培训', department=deps[0])))
        consult = Consultations(self.store)
        consult.change(dict(action='save', revision=consult.read('2026-12')['revision'],
                            entry=dict(kind='MDT', department=deps[0], planned='2026-12-20', time='09:00',
                                       location='合成讨论室', invited=deps[:2], notified=[deps[1]],
                                       cases=[dict(number='00017', discussed=False)])))
        tech = Technology(self.store)
        tech.change(dict(action='catalog', revision=tech.read()['revision'],
                         entry=dict(code='001', name='合成技术')))
        quality = Quality(self.store)
        data = dict(month='2026-12', due='2026-12-30', mode='monthly', kind='blood', source='合成清单',
                    method='mixed', inspectors=staff['ids'][:2], rows=test_quality.roster(), rate='25')
        plan = quality.change(dict(data, action='preview'))
        quality.change(test_quality.publish_body(data, plan))

    def restore(self, file):
        return self.request('/api/restore', dict(file=base64.b64encode(file.read_bytes()).decode('ascii')))

    def snapshot(self):
        return (self.store.history(), Training(self.store).read()['items'],
                Consultations(self.store).read('2026-12')['items'], Technology(self.store).read()['catalog'],
                Quality(self.store).change(dict(action='list', month='2026-12'))['rows'])

    def test_full_copy_old_copy_and_late_failure_rollback(self):
        old = self.store.backup(self.server.backups)
        initial = self.snapshot()
        self.populate()
        self.assertEqual(self.request('/api/quality/overview')['pending'], 4)
        full = self.store.backup(self.server.backups)
        expected = self.snapshot()
        self.assertTrue(all(expected[1:]))
        self.restore(old)
        self.assertEqual(self.snapshot(), initial)
        with patch('medical_admin.quality.restore_quality',
                   side_effect=ValidationError('合成末步失败')) as final_step:
            with self.assertRaises(HTTPError) as caught:
                self.restore(full)
            with caught.exception as response:
                self.assertEqual(response.code, 400)
                self.assertIn('合成末步失败', response.read().decode('utf-8'))
            final_step.assert_called_once()
        self.assertEqual(self.snapshot(), initial)
        self.restore(full)
        self.assertEqual(self.snapshot(), expected)
        self.store.check_backup(self.store.path)
