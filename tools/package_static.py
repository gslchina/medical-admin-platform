"""Stage exactly the offline static assets shipped by both packaging scripts."""
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from medical_admin.modules import PACKAGED_ASSETS, SHARED_CODE, SHARED_DATA, STATIC_FILES
from scripts.package_guide import GUIDE_FILES


PORTABLE_REQUIRED = ('requirements.txt', 'launcher.py', 'scripts/packaged_smoke.py', *GUIDE_FILES,
                     *SHARED_CODE, *PACKAGED_ASSETS)


def checked(root, name):
    source = root / name
    if source.resolve() != source or not source.is_file():
        raise ValueError(f'Missing or linked desktop resource: {name}')
    return source


def copy_files(source, target, names):
    for name in names:
        out = target / name
        out.parent.mkdir(parents=True, exist_ok=True)
        with checked(source, name).open('rb') as incoming, out.open('xb') as outgoing:
            shutil.copyfileobj(incoming, outgoing)


def stage_static(source, destination):
    source, destination = Path(source).absolute(), Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    copy_files(source, destination, STATIC_FILES)
    return destination


def stage_assets(root, directory):
    """Validate the entire allowlist before writing anything into the staging area."""
    root, directory = Path(root).resolve(), Path(directory)
    for name in PACKAGED_ASSETS:
        checked(root, name)
    stage_static(root / 'medical_admin/static', directory / 'static')
    (directory / 'qc_portal').mkdir()
    copy_files(root, directory, SHARED_DATA)
    return directory


if __name__ == '__main__':
    cache = ROOT / 'tools/.cache/package'
    cache.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix='static-', dir=cache))
    print(stage_assets(ROOT, directory))
