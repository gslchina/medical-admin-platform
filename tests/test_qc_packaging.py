"""Exercise the desktop QC package boundary with synthetic files only."""
from pathlib import Path
import tempfile
import unittest

from tools.package_static import stage_assets


class QualityAssets(unittest.TestCase):
    editor = ('qc_portal/jiangsu.json', 'qc_portal/static/forms.js', 'qc_portal/static/forms.css')
    workbench = (
        'quality.js', 'quality-ui.js', 'quality-dispatch.js', 'quality.css',
        'app.js', 'contacts.js', 'contacts.css', 'data-tools.js', 'technology.js',
        'workspaces.js', 'workspaces.css', 'login.html', 'login.js', 'login.css',
        'index.html', 'style.css', 'office.css', 'office.js', 'search.js',
        'images/login-hero.png', 'personnel-portraits.png', 'pinyin-pro.js', 'pinyin-pro.LICENSE.txt',
    )

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / '合成源码'
        self.target = Path(folder.name) / 'assets'
        for name in self.workbench:
            self.write('medical_admin/static/' + name)
        for name in self.editor[1:]:
            self.write(name)

    def write(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding='utf-8')

    def test_editor_only_no_standalone_site(self):
        self.write(self.editor[0])
        self.write('qc_portal/static/index.html')
        self.write('qc_portal/static/app.js')
        self.write('qc_portal/local.json')
        self.write('medical_admin/static/styleguide.html')
        self.write('medical_admin/static/not-registered.js')
        stage_assets(self.root, self.target)
        actual = {p.relative_to(self.target).as_posix(): p.read_text(encoding='utf-8')
                  for p in self.target.rglob('*') if p.is_file()}
        expected = {name: name for name in self.editor}
        expected.update({'static/'+name: 'medical_admin/static/'+name for name in self.workbench})
        self.assertEqual(actual, expected)

    def test_missing_or_linked_workspace_stops_before_copying(self):
        self.write(self.editor[0])
        path = self.root / 'medical_admin/static/workspaces.js'
        saved = path.with_suffix('.fixture')
        path.rename(saved)
        with self.assertRaisesRegex(ValueError, 'workspaces.js'):
            stage_assets(self.root, self.target)
        self.assertFalse(self.target.exists())
        try:
            path.symlink_to(saved)
        except OSError:
            self.skipTest('The build user cannot create symbolic links')
        with self.assertRaisesRegex(ValueError, 'workspaces.js'):
            stage_assets(self.root, self.target)
        self.assertFalse(self.target.exists())

    def test_missing_or_linked_rules_stop_packaging(self):
        with self.assertRaisesRegex(ValueError, 'jiangsu.json'):
            stage_assets(self.root, self.target)
        self.assertFalse(self.target.exists())
        self.write('other.json')
        try:
            (self.root / self.editor[0]).symlink_to(self.root / 'other.json')
        except OSError:
            self.skipTest('The build user cannot create symbolic links')
        with self.assertRaisesRegex(ValueError, 'jiangsu.json'):
            stage_assets(self.root, self.target)
        self.assertFalse(self.target.exists())
