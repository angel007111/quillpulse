param(
    [Parameter(Mandatory = $true)][string]$WixPath,
    [ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version = '1.2.0'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root 'dist'
$stage = Join-Path ([System.IO.Path]::GetTempPath()) "VoicInpuPC-release-$PID"
$portable = Join-Path $stage 'QuillPulse'
$assets = Join-Path $portable 'assets'
New-Item -ItemType Directory -Force -Path $dist,$assets | Out-Null
$manifestPath = Join-Path $PSScriptRoot 'dependencies.json'
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding utf8 | ConvertFrom-Json
foreach ($dependency in $manifest.common) {
    $local = Join-Path $root $dependency.target
    if (-not (Test-Path -LiteralPath $local -PathType Leaf) -or
        (Get-FileHash -LiteralPath $local).Hash -ne $dependency.sha256) {
        throw "Run setup-assets.ps1 to prepare the bundled file: $($dependency.target)"
    }
    Copy-Item -LiteralPath $local -Destination (Join-Path $portable $dependency.target)
}

$compiler = Join-Path $env:SystemRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$launcher = Join-Path $portable 'QuillPulse.exe'
$icon = Join-Path $root 'assets\app.ico'
$source = Join-Path $PSScriptRoot 'Launcher.cs'
$references = @('/reference:System.IO.Compression.dll','/reference:System.IO.Compression.FileSystem.dll','/reference:System.Web.Extensions.dll')
& $compiler /nologo /target:winexe /platform:anycpu /optimize+ /codepage:65001 @references "/win32icon:$icon" "/out:$launcher" $source
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

foreach ($name in 'audio_files.py','desktop_ui.py','localization.py','preferences.py','speech_models.py','voice_input.py','windows_io.py','tinyasr-worker.cjs','README.md','README.en.md') {
    Copy-Item -LiteralPath (Join-Path $root $name) -Destination $portable
}
Copy-Item -LiteralPath $icon -Destination $assets
Copy-Item -LiteralPath $manifestPath -Destination $portable

$wixObject = Join-Path $stage 'VoiceInput.wixobj'
$package = Join-Path $dist "QuillPulse-$Version-Windows.msi"
$archive = Join-Path $dist "QuillPulse-$Version-Windows-Portable.zip"
$candle = Join-Path $WixPath 'candle.exe'
$light = Join-Path $WixPath 'light.exe'
& $candle -nologo -out $wixObject "-dStage=$portable" "-dVersion=$Version" (Join-Path $PSScriptRoot 'VoiceInput.wxs')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $light -nologo -spdb -out $package $wixObject
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Compress-Archive -LiteralPath $portable -DestinationPath $archive -Force
$checksums = foreach ($artifact in $archive,$package) {
    $sha256 = (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLowerInvariant()
    "$sha256  $(Split-Path -Leaf $artifact)"
}
Set-Content -LiteralPath (Join-Path $dist 'SHA256SUMS.txt') -Value $checksums -Encoding Ascii
Get-Item -LiteralPath $archive,$package | Select-Object Name,Length
