# Local binary only. Does not sign in, modify PATH, create a profile or start a tunnel.
$ErrorActionPreference = 'Stop'
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Windows x64 only' }
$version = 'v0.0.23'
$digest = '9a6916c05318ec1eca4caeb2b1706e6f888560476633784aa93b887519bc5e36'
$name = "tunnel-client-$version-windows-amd64.zip"
$uri = "https://github.com/openai/tunnel-client/releases/download/$version/$name"
$dest = Join-Path (Split-Path -Parent $PSScriptRoot) '.tools'
New-Item -ItemType Directory -Force -Path $dest | Out-Null
if ((Get-Item -LiteralPath $dest).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected link' }
$archive = Join-Path $dest $name
if (!(Test-Path -LiteralPath $archive)) {
    $tmp = Join-Path $dest ([guid]::NewGuid().ToString() + '.partial')
    Invoke-WebRequest -UseBasicParsing -Uri $uri -OutFile $tmp -TimeoutSec 120
    if ((Get-FileHash -LiteralPath $tmp -Algorithm SHA256).Hash -ne $digest) { throw 'SHA-256 mismatch' }
    Move-Item -LiteralPath $tmp -Destination $archive
}
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $digest) { throw 'SHA-256 mismatch' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead($archive)
try {
    $exe = @($zip.Entries | Where-Object Name -eq 'tunnel-client.exe')
    if ($exe.Count -ne 1) { throw 'Unexpected release shape' }
    $target = Join-Path $dest 'tunnel-client.exe'
    if (Test-Path -LiteralPath $target) {
        $stream = $exe[0].Open()
        try {
            if ((Get-FileHash -Algorithm SHA256 -InputStream $stream).Hash -ne (Get-FileHash -LiteralPath $target).Hash) { throw 'Different binary already exists' }
        } finally { $stream.Dispose() }
    } else {
        [IO.Compression.ZipFileExtensions]::ExtractToFile($exe[0],$target,$false)
    }
    Get-FileHash -LiteralPath $target -Algorithm SHA256
} finally { $zip.Dispose() }
