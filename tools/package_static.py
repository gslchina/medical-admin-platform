"""Stage exactly the offline static assets shipped by both packaging scripts."""
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REVIEW_ONLY = {'styleguide.html', 'styleguide.js', 'styleguide.css'}

def stage_static(source, destination):
    source, destination = Path(source), Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    for path in source.rglob('*'):
        if path.is_file() and path.name not in REVIEW_ONLY:
            target = destination / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    return destination

if __name__ == '__main__':
    cache = ROOT / 'tools/.cache/package'
    cache.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix='static-', dir=cache))
    print(stage_static(ROOT / 'medical_admin/static', directory / 'static'))
