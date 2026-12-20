$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 is required.' }
$BuildEnv = Join-Path ([IO.Path]::GetTempPath()) ("medical-build-" + [guid]::NewGuid())
py -3.12 -m venv $BuildEnv
if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 x64 on the build machine first.' }
$BuildPython = Join-Path $BuildEnv 'Scripts/python.exe'
& $BuildPython -m pip install -r requirements.txt pyinstaller==6.11.1 playwright==1.66.1
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $BuildPython -B scripts/check_build.py
if ($LASTEXITCODE -ne 0) { throw 'Business tests failed.' }
$StaticAssets = & $BuildPython tools/package_static.py
if ($LASTEXITCODE -ne 0) { throw 'Static asset staging failed.' }
& $BuildPython -m PyInstaller --noconfirm --clean --windowed --name MedicalAdmin --add-data "$StaticAssets;medical_admin/static" --collect-all pypdfium2_raw launcher.py
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
& $BuildPython scripts/packaged_smoke.py dist/MedicalAdmin/MedicalAdmin.exe
if ($LASTEXITCODE -ne 0) { throw 'Packaged service validation failed.' }
& $BuildPython scripts/package_guide.py dist/MedicalAdmin
if ($LASTEXITCODE -ne 0) { throw 'Offline guide staging failed.' }
Compress-Archive -Path 'dist/MedicalAdmin' -DestinationPath 'dist/MedicalAdmin-Windows-x64.zip' -Force
Write-Host 'Built dist/MedicalAdmin-Windows-x64.zip. Extract before running MedicalAdmin.exe.'
