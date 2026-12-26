"""Assemble a Windows x64 test candidate from offline, platform-specific inputs.

Run from a Git checkout. No installation, extraction into the repo, or network.
Use a verified install_only_stripped CPython archive and the Windows wheel target.
The native Windows build and the Windows 10/11 acceptance remain separate.
"""
import argparse
import base64
import csv
from hashlib import sha256
import io
import ntpath
import shutil
from pathlib import Path, PurePosixPath, PureWindowsPath
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(ROOT))
from scripts.package_guide import GUIDE_FILES
from medical_admin.modules import PACKAGED_ASSETS, REVIEW_ONLY
from tools.package_static import PORTABLE_REQUIRED

RUNTIME_SHA256 = '8fe9f8c25a2a43875d454b3547e2206f4338c85252a6209e3807836c2d2b1c2e'
WHEELS = {'cffi-2.1.1', 'cryptography-50.0.2', 'et_xmlfile-2.0.0', 'openpyxl-3.1.5',
          'pillow-13.0.0', 'pycparser-3.12', 'pypdfium2-5.13.0'}
NATIVE = {'.dll', '.pyd', '.exe'}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def reserved_segment(part):
    if hasattr(ntpath, 'isreserved'):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()  # Python 3.12


def safe_path(name):
    path = PurePosixPath(name)
    check(not path.is_absolute() and '\\' not in name and ':' not in name
          and path.as_posix() == name and path.parts
          and all(p not in ('.', '..') and p.rstrip(' .') == p and
                  not reserved_segment(p) for p in path.parts), name)
    return path


def check_native(name, data):
    check(data.startswith(b'MZ') and len(data) > 64, name)
    offset = struct.unpack_from('<I', data, 60)[0]
    check(data[offset:offset+6] == b'PE\0\0\x64\x86', f'Not Windows AMD64: {name}')


def runtime_files(archive):
    check(sha256(archive.read_bytes()).hexdigest() == RUNTIME_SHA256, 'Unexpected CPython archive')
    with tarfile.open(archive, 'r:gz') as entries:
        for entry in entries:
            if entry.isdir():
                continue
            name = safe_path(entry.name)
            check(entry.isfile() and name.parts[0] == 'python', entry.name)
            path = name.relative_to('python')
            if '__pycache__' in path.parts or path.parts[0] in ('Scripts', 'include', 'libs'):
                continue
            if path.parts[:2] in (('Lib', 'site-packages'), ('Lib', 'ensurepip')):
                continue
            yield 'runtime/'+str(path), entries.extractfile(entry).read()


def package_files(folder):
    metadata = sorted(folder.glob('*.dist-info'))
    check({p.name.removesuffix('.dist-info') for p in metadata} == WHEELS, 'Unexpected dependencies')
    for info in metadata:
        check(not info.is_symlink() and not (info/'RECORD').is_symlink(), info.name)
        record = (info/'RECORD').read_text(encoding='utf-8')
        for filename, expected, length in csv.reader(io.StringIO(record)):
            path = safe_path(filename)
            if path.parts[0] == 'bin':  # POSIX wrappers contain paths to the build machine.
                continue
            source = folder/path
            check(not source.is_symlink() and source.resolve().is_relative_to(folder.resolve()), filename)
            data = source.read_bytes()
            if filename != info.name+'/RECORD':
                digest = base64.urlsafe_b64encode(sha256(data).digest()).decode('ascii').rstrip('=')
                check('sha256='+digest == expected and str(len(data)) == length, filename)
            yield 'runtime/Lib/site-packages/'+filename, data


def app_files():
    # Read only tracked runtime files, never the contents of a data directory.
    fixed = PORTABLE_REQUIRED
    names = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', '-z', 'HEAD',
                                     '--', 'medical_admin', *fixed], cwd=ROOT).decode('utf-8').split('\0')
    # A newly imported module may not be visible in HEAD at all, even after staging.
    python_files = subprocess.check_output(['git', 'ls-files', '--cached', '--others', '--exclude-standard',
                                            '-z', '--', ':(top,glob)medical_admin/*.py'], cwd=ROOT)
    required = set(fixed) | set(filter(None, python_files.decode('utf-8').split('\0')))
    missing = sorted(required.difference(names))
    check(not missing, 'Missing tracked application input: ' + ', '.join(missing))
    for name in filter(None, names):
        path = safe_path(name)
        if path.name in REVIEW_ONLY:
            continue
        code = path.parent == PurePosixPath('medical_admin') and path.suffix == '.py'
        check(code or name in fixed, name)
        source = ROOT/path
        check(not source.is_symlink() and source.resolve().is_relative_to(ROOT), name)
        stored = subprocess.check_output(['git', 'show', 'HEAD:'+name], cwd=ROOT)
        data = source.read_bytes()
        check(data == stored or (path.suffix not in {'.png', '.webp'} and data.replace(b'\r\n', b'\n') == stored),
              'Uncommitted runtime input: '+name)
        yield name, data


def command(script):
    lines = ['@echo off', 'setlocal DisableDelayedExpansion', 'pushd "%~dp0" || exit /b 1',
             r'"runtime\python.exe" -E -s -B -X utf8 '+script, 'set "result=%errorlevel%"',
             'popd', 'if not "%result%"=="0" pause', 'exit /b %result%']
    return ('\r\n'.join(lines)+'\r\n').encode('ascii')


def validate_versions(requirements):
    for line in requirements.splitlines():
        pin = line.partition('#')[0].strip()
        if pin:
            package, _, version = pin.partition('==')
            identity = package.lower().replace('-', '_')+'-'+version
            check(identity in WHEELS, 'Wheel target does not match project requirement: '+pin)


def build(runtime, packages, output):
    validate_versions((ROOT/'requirements.txt').read_text(encoding='utf-8'))
    check(output.suffix == '.zip' and not output.exists(), 'Use a new ZIP destination')
    seen, native = {}, []
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        target = Path(scratch)/output.name
        with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
            def add(name, content):
                path = safe_path(name)
                check(name.casefold() not in seen, 'Duplicate input: '+name)
                check(not {'data', 'auth.json', 'backups', 'attachments', '__pycache__'}.intersection(
                    path.parts if path.parts[0] != 'runtime' else ()), name)
                check(not name.endswith(('.sqlite', '.sqlite3', '.db', '.pyc', '.local.json')), name)
                if path.suffix.lower() in NATIVE:
                    check_native(name, content)
                    native.append(name)
                seen[name.casefold()] = (name, sha256(content).hexdigest())
                item = zipfile.ZipInfo('MedicalAdmin/'+name, (2026, 12, 20, 0, 0, 0))
                item.create_system, item.external_attr = 0, 0x20
                bundle.writestr(item, content, compress_type=zipfile.ZIP_DEFLATED)
            for group in (runtime_files(runtime), package_files(packages), app_files()):
                for name, content in group:
                    add(name, content)
            add('启动医务工作台.cmd', command('launcher.py --port 18765 --data-dir data'))
            add('合成自检.cmd', command(r'scripts\packaged_smoke.py --source').replace(
                b'if not "%result%"=="0" pause', b'pause'))
            add('先读我.txt', (
                'Windows x64 离线试用候选包\r\n'
                '请先完整解压到新的短路径，例如 D:\\MedicalTrial 。勿覆盖现有程序或资料。\r\n'
                '先双击“合成自检.cmd”，只在临时目录测试。出现 PASS 后按任意键关闭。\r\n'
                '确认其他版本都已退出后，再双击“启动医务工作台.cmd”。请勿关闭运行窗口。\r\n'
                '试用地址为 http://127.0.0.1:18765 。只填合成资料。通过右上角的退出程序关闭服务。业务资料保存在本目录的 data 文件夹。\r\n'
                '本候选包尚待 Windows 10 和 11 实机验收。请勿用于正式业务。详见 docs 下的使用说明。\r\n'
            ).encode('utf-8-sig'))
            required = {'runtime/python.exe', 'runtime/python312.dll', 'runtime/dlls/sqlite3.dll',
                        'runtime/dlls/_sqlite3.pyd', 'runtime/lib/site-packages/pypdfium2_raw/pdfium.dll',
                        *(name.casefold() for name in PACKAGED_ASSETS)}
            check(not required.difference(seen), sorted(required.difference(seen)))
            manifest = ''.join(digest+'  '+name+'\n' for name, digest in sorted(seen.values()))
            add('SHA256SUMS.txt', manifest.encode('utf-8'))
        with zipfile.ZipFile(target) as bundle:
            check(bundle.testzip() is None and len(bundle.namelist()) == len(seen), 'ZIP integrity')
            for name, digest in seen.values():
                check(sha256(bundle.read('MedicalAdmin/'+name)).hexdigest() == digest, name)
        # Same-directory hard link publishes a complete file without replacing an old candidate.
        try:
            output.hardlink_to(target)
        except FileExistsError:
            raise
        except OSError:
            # Removable drives may not support hard links.
            with output.open('xb') as dest, target.open('rb') as source:
                shutil.copyfileobj(source, dest)
        check(sha256(output.read_bytes()).digest() == sha256(target.read_bytes()).digest(),
              'Output read-back failed')
    print('Files:', len(seen), 'AMD64 binaries:', len(native), 'SHA-256:', sha256(output.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', required=True, type=Path)
    parser.add_argument('--packages', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    options = parser.parse_args()
    build(options.runtime, options.packages, options.output)
