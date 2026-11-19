#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
    echo 'Build on an Apple Silicon Mac with native arm64 Python 3.12.' >&2
    exit 1
fi
BUILD_PYTHON="${PYTHON:-python3.12}"
"$BUILD_PYTHON" -c 'import platform,sys; assert sys.version_info[:2] == (3,12) and platform.machine() == "arm64", "Use Python 3.12 arm64"'
"$BUILD_PYTHON" -m venv .build-mac-env
BUILD_PYTHON="$PWD/.build-mac-env/bin/python"
"$BUILD_PYTHON" -m pip install -r requirements.txt pyinstaller==6.22.3
"$BUILD_PYTHON" -m unittest discover -s tests -v
STATIC_ASSETS=$("$BUILD_PYTHON" tools/package_static.py)
"$BUILD_PYTHON" -m PyInstaller --noconfirm --clean --windowed --name MedicalAdmin \
    --target-arch arm64 --osx-bundle-identifier org.gslchina.medicaladmin \
    --add-data "$STATIC_ASSETS:medical_admin/static" launcher.py
"$BUILD_PYTHON" scripts/packaged_smoke.py dist/MedicalAdmin.app/Contents/MacOS/MedicalAdmin
ditto -c -k --sequesterRsrc --keepParent dist/MedicalAdmin.app dist/MedicalAdmin-macOS-arm64.zip
echo 'Built dist/MedicalAdmin-macOS-arm64.zip (local ad-hoc signature; not notarized).'
