$ErrorActionPreference = 'Stop'
$assets = Join-Path $PSScriptRoot 'assets'
New-Item -ItemType Directory -Force -Path $assets | Out-Null

$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'release/dependencies.json') -Raw -Encoding utf8 | ConvertFrom-Json
foreach ($file in $manifest.common) {
    $destination = Join-Path $PSScriptRoot $file.target
    if ((Test-Path -LiteralPath $destination) -and (Get-FileHash -LiteralPath $destination).Hash -eq $file.sha256) {
        continue
    }
    $temporary = "$destination.download"
    Write-Host "TinyASR $($file.target)"
    try {
        & curl.exe --fail --location --silent --show-error --retry 2 --max-time 180 --output $temporary $file.url
        if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $temporary).Hash -ne $file.sha256) {
            throw "Download failed for $($file.target)"
        }
        Move-Item -LiteralPath $temporary -Destination $destination -Force
    } finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
    }
}
Write-Host 'TinyASR assets are ready.'
