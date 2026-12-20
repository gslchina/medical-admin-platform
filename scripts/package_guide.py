"""Stage only the offline instructions and the synthetic figures they reference."""
import argparse
import copy
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
GUIDE_FILES = (
    'docs/使用说明.md',
    'docs/人员维护与去向记录.md',
    'docs/reviews/personnel-change-20261108/person-detail-1440.webp',
    'docs/reviews/personnel-change-20261108/department-1440.webp',
)


def stage_guide(destination):
    for name in GUIDE_FILES:
        source = ROOT / name
        target = destination / Path(name).relative_to('docs')
        if (source.is_symlink() or not source.resolve().is_relative_to(ROOT / 'docs')
                or not target.resolve().is_relative_to(destination.resolve())):
            raise ValueError(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open('rb') as incoming, target.open('xb') as outgoing:
            shutil.copyfileobj(incoming, outgoing)


# Double-clicking the app itself uses the regular profile. Keep it one level down
# and provide an explicit test-only launch path on a separate loopback port.
MAC_TRIAL = r'''#!/bin/bash
set -eu
cd "$(dirname "$0")"
if [[ $# -gt 1 || ( $# == 1 && "${1:-}" != --no-browser ) ]]; then exit 2; fi
if [[ -L TrialData || ! -w . ]]; then
    echo '请将试用包完整解压到新的可写文件夹。'
    exit 1
fi
if /usr/sbin/lsof -nP -iTCP:18765 -sTCP:LISTEN -t >/dev/null; then
    echo '试用端口已占用。请先从现有试用工作台右上角退出程序。'
    exit 1
fi
echo '试用资料在本文件夹的 TrialData 中。只使用合成资料。请保留此窗口，从网页右上角退出程序。'
exec "./程序/MedicalAdmin.app/Contents/MacOS/MedicalAdmin" --port 18765 --data-dir "$PWD/TrialData" "$@"
'''

MAC_README = """医务工作台 · Apple 芯片 Mac 离线试用

解压整个文件夹，双击“启动试用.command”。使用合成资料，保留打开的终端窗口。
试用地址为 http://127.0.0.1:18765，试用资料保存在本文件夹 TrialData 中。
不要直接打开“程序”里的应用，那会使用常规资料目录与端口。
退出时选择网页右上角“管理员 → 退出程序”。下次在原试用文件夹启动。
包内程序仅有本地签名，未经 Apple 公证。若被拦截，请停下核对来源，勿关闭系统保护。
操作与换机步骤见 docs/使用说明.md。请勿覆盖旧资料，勿用于正式业务。
"""


def mac_trial(app, output):
    if (app.name != 'MedicalAdmin.app' or not app.is_dir() or app.is_symlink()
            or output.suffix != '.zip' or output.exists()):
        raise ValueError('Provide a built MedicalAdmin.app and a new ZIP destination')
    subprocess.run(['codesign', '--verify', '--deep', '--strict', app], check=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        trial = Path(folder) / '医务工作台试用'
        stage_guide(trial / 'docs')
        (trial / '程序').mkdir()
        subprocess.run(['ditto', app, trial / '程序' / app.name], check=True)
        launcher = trial / '启动试用.command'
        launcher.write_text(MAC_TRIAL, encoding='utf-8', newline='\n')
        launcher.chmod(0o755)
        (trial / '先读我.txt').write_text(MAC_README, encoding='utf-8')
        archive = Path(folder) / 'trial.zip'
        subprocess.run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', trial, archive],
                       check=True)
        # ditto stores UTF-8 names without always setting the language encoding
        # flag. Preserve Apple metadata, Unix modes and symlink contents.
        labeled = Path(folder) / 'utf8.zip'
        with ZipFile(archive, metadata_encoding='utf-8') as source, ZipFile(labeled, 'x') as dest:
            names = source.namelist()
            for item in source.infolist():
                dest.writestr(copy.copy(item), source.read(item))
        with ZipFile(labeled) as bundle:
            if bundle.namelist() != names or bundle.testzip() is not None:
                raise ValueError('Failed archive validation')
        with labeled.open('rb') as source, output.open('xb') as dest:
            shutil.copyfileobj(source, dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--mac-trial', type=Path, metavar='MedicalAdmin.app')
    args = parser.parse_args()
    if args.mac_trial:
        mac_trial(args.mac_trial, args.destination)
    else:
        stage_guide(args.destination)
