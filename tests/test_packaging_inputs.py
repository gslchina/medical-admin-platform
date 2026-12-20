"""Offline build input checks with synthetic bytes only."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re
import tempfile
import unittest

from scripts.package_guide import stage_guide

script=Path(__file__).resolve().parents[1]/'scripts/build-windows-portable.py'
spec=spec_from_file_location('portable_packaging',script)
packaging=module_from_spec(spec)
spec.loader.exec_module(packaging)


class WindowsStaging(unittest.TestCase):
    def test_paths_must_be_relative_canonical_and_unambiguous_on_windows(self):
        for name in ('../escape.py','abc/../../file','/one','folder//file',r'lib\file','C:/file',
                     'file:other','folder/con.txt','lib/aux','trailing.','test '):
            with self.subTest(name=name), self.assertRaises(ValueError):
                packaging.safe_path(name)
        self.assertEqual(str(packaging.safe_path('docs/使用说明.md')),'docs/使用说明.md')

    def test_machine_and_requirements_match(self):
        packet=bytearray(192)
        packet[:2]=b'MZ'
        packet[60:64]=(128).to_bytes(4,'little')
        packet[128:134]=b'PE\0\0\x64\x86'
        packaging.check_native('sample.pyd',packet)
        packet[132:134]=b'\x4c\x01'
        with self.assertRaises(ValueError):
            packaging.check_native('sample.pyd',packet)
        packaging.validate_versions('Pillow==13.0.0\net-xmlfile==2.0.0 # current')
        with self.assertRaises(ValueError):
            packaging.validate_versions('Pillow==0.0.1')

    def test_bad_runtime_missing_packages_and_existing_output_fail_closed(self):
        with tempfile.TemporaryDirectory() as scratch:
            root=Path(scratch)
            runtime=root/'runtime.tar.gz'
            runtime.write_bytes(b'incomplete')
            output=root/'candidate.zip'
            with self.assertRaisesRegex(ValueError,'Unexpected CPython'):
                packaging.build(runtime,root,output)
            self.assertFalse(output.exists())
            with self.assertRaisesRegex(ValueError,'Unexpected dependencies'):
                list(packaging.package_files(root))
            output.write_bytes(b'previous candidate')
            with self.assertRaisesRegex(ValueError,'new ZIP'):
                packaging.build(runtime,root,output)
            self.assertEqual(output.read_bytes(),b'previous candidate')

    def test_offline_guide_includes_local_links_and_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / '试用 说明'
            stage_guide(folder)
            expected = {Path(p).relative_to('docs') for p in packaging.GUIDE_FILES}
            self.assertEqual({p.relative_to(folder) for p in folder.rglob('*') if p.is_file()}, expected)
            guide = folder / '使用说明.md'
            text = guide.read_text(encoding='utf-8')
            for url in re.findall(r'\]\(([^)]+)\)', text):
                if url.startswith('#'):
                    self.assertIn('## ' + url[1:], text)
                else:
                    self.assertIn(Path(url), expected)
                    self.assertTrue((folder / url).is_file())
            guide.write_text('已存在的试用说明', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                stage_guide(folder)
            self.assertEqual(guide.read_text(encoding='utf-8'), '已存在的试用说明')
