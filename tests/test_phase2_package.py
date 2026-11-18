import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from package_static import stage_static

class PackagedStatic(unittest.TestCase):
    def test_actual_staged_assets_exclude_review_page(self):
        with tempfile.TemporaryDirectory() as folder:
            target=stage_static(ROOT/'medical_admin/static',Path(folder)/'static')
            archive=Path(folder)/'static.zip'
            with zipfile.ZipFile(archive,'w') as z:
                for path in target.rglob('*'):
                    if path.is_file():z.write(path,path.relative_to(target))
            with zipfile.ZipFile(archive) as z:
                self.assertIn('app.js',z.namelist())
                self.assertIn('contacts.js',z.namelist()) if (ROOT/'medical_admin/static/contacts.js').exists() else None
                self.assertFalse(any(Path(name).name.startswith('styleguide.') for name in z.namelist()))
            for script in ['build-windows.ps1','build-macos.sh']:
                text=(ROOT/'scripts'/script).read_text(encoding='utf-8')
                self.assertIn('tools/package_static.py',text)
                self.assertNotIn("--add-data 'medical_admin/static",text)
