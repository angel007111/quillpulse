param([string]$OutputName = 'VoiceInput.exe')

$ErrorActionPreference = 'Stop'
$build = Join-Path ([System.IO.Path]::GetTempPath()) "VoicInpuPC-build-$PID"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $build 'cache'
$source = Join-Path $PSScriptRoot 'voice_input.py'
$worker = Join-Path $PSScriptRoot 'tinyasr-worker.cjs'
$icon = Join-Path $PSScriptRoot 'assets\app.ico'
$qtDependencies = Join-Path ([System.IO.Path]::GetTempPath()) 'VoicInpuPC-neon-deps'
if (Test-Path -LiteralPath $qtDependencies) {
    $env:PYTHONPATH = "$qtDependencies;$env:PYTHONPATH"
}
python -c "from PySide6 import QtWidgets; import av"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m PyInstaller --noconfirm --onefile --windowed --name VoiceInput `
    --workpath (Join-Path $build 'work') --specpath $build --distpath (Join-Path $build 'dist') `
    --exclude-module numpy --exclude-module tkinter `
    --add-data "$worker;." --icon $icon $source
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$compiled = Join-Path $build 'dist\VoiceInput.exe'
Copy-Item -LiteralPath $compiled -Destination (Join-Path $PSScriptRoot $OutputName) -Force
