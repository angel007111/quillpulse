$ErrorActionPreference = 'Stop'
$revision = '39021c5372df3d311c9968583c60331e03ab097b'
$upstream = "https://raw.githubusercontent.com/dkaraush/tinyasr/$revision"
$assets = Join-Path $PSScriptRoot 'assets'
New-Item -ItemType Directory -Force -Path $assets | Out-Null

$files = [ordered]@{
    'web/tinyasr.wasm' = 'FEAF674F85B66FF80243397F3C10F103D5EEF92FFAE277490601EA45AF2EB0E7'
    'web/tinyasr-relaxed.wasm' = '02F5B68C069A71596817992ADFDFEB1657E979B39FDB9463C48ECBEF7ACF1E1D'
    'models/en-ru-uk.tzf.gz' = '5215D4E6C90B9C119F1267862D83833BA5B6EA9C28C5DF4EBEFE4265E26F2F53'
    'models/silero_vad.onnx.gz' = '4F4FD094F7D05A852D037C5C190C91FD2C0B87047F4F788DA63AD7322E7FBC13'
    'LICENSE' = '3972DC9744F6499F0F9B2DBF76696F2AE7AD8AF9B23DDE66D6AF86C9DFB36986'
}

foreach ($file in $files.Keys) {
    $destination = Join-Path $assets (Split-Path $file -Leaf)
    if ((Test-Path -LiteralPath $destination) -and (Get-FileHash -LiteralPath $destination).Hash -eq $files[$file]) {
        continue
    }
    $temporary = "$destination.download"
    Write-Host "TinyASR: $file"
    try {
        & curl.exe --fail --location --silent --show-error --retry 2 --max-time 180 --output $temporary "$upstream/$file"
        if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $temporary).Hash -ne $files[$file]) {
            throw "Download failed: $file"
        }
        Move-Item -LiteralPath $temporary -Destination $destination -Force
    } finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
    }
}
Write-Host 'TinyASR assets are ready.'
