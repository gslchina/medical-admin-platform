#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
    echo 'Build on an Apple Silicon Mac with native arm64 Python 3.12.' >&2
    exit 1
fi
BUILD_PYTHON="${PYTHON:-python3.12}"
"$BUILD_PYTHON" -c 'import platform,sys; assert sys.version_info[:2] == (3,12) and platform.machine() == "arm64", "Use Python 3.12 arm64"'
if [[ $# == 0 ]]; then
    BUILD_ENV=$(mktemp -d "${TMPDIR:-/tmp}/medical-build.XXXXXXXX")
    echo "Temporary build environment: $BUILD_ENV"
    "$BUILD_PYTHON" -m venv "$BUILD_ENV"
    BUILD_PYTHON="$BUILD_ENV/bin/python"
    "$BUILD_PYTHON" -m pip install -r requirements.txt -r scripts/requirements-build.txt
elif [[ $# != 1 || "$1" != --use-existing-env ]]; then
    echo 'Usage: PYTHON=/path/to/python bash scripts/build-macos.sh [--use-existing-env]' >&2
    exit 2
fi
"$BUILD_PYTHON" -c 'import PyInstaller, cryptography, openpyxl, PIL, pypdfium2'
"$BUILD_PYTHON" -B scripts/check_build.py
OUTPUT_DIR="${MEDICAL_DIST_DIR:-$PWD/dist}"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/medical-pyi.XXXXXXXX")
STATIC_ASSETS=$("$BUILD_PYTHON" tools/package_static.py)
"$BUILD_PYTHON" -m PyInstaller --noconfirm --clean --windowed --name MedicalAdmin \
    --workpath "$WORK/build" --specpath "$WORK" --distpath "$OUTPUT_DIR" \
    --target-arch arm64 --osx-bundle-identifier org.gslchina.medicaladmin \
    --add-data "$STATIC_ASSETS/static:medical_admin/static" \
    --add-data "$STATIC_ASSETS/qc_portal:qc_portal" --collect-all pypdfium2_raw launcher.py
APP="$OUTPUT_DIR/MedicalAdmin.app"
codesign --verify --deep --strict "$APP"
"$BUILD_PYTHON" -B scripts/packaged_smoke.py "$APP/Contents/MacOS/MedicalAdmin"
ditto -c -k --sequesterRsrc --keepParent "$APP" "$OUTPUT_DIR/MedicalAdmin-macOS-arm64.zip"
echo "Built $OUTPUT_DIR/MedicalAdmin-macOS-arm64.zip (local ad-hoc signature, not notarized)."
