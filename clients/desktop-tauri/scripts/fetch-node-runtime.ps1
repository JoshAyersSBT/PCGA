$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $release = 'v24.21.0'
    $folder = "node-$release-win-x64"
    $name = "$folder.zip"
    $uri = "https://nodejs.org/dist/$release"
    $cache = New-Item -ItemType Directory -Path .build -Force
    $archive = Join-Path $cache.FullName $name
    $checksums = Join-Path $cache.FullName 'SHASUMS256.txt'
    Invoke-WebRequest -Uri "$uri/$name" -OutFile $archive
    Invoke-WebRequest -Uri "$uri/SHASUMS256.txt" -OutFile $checksums
    $line = Get-Content -LiteralPath $checksums | Where-Object { $_ -match ('\s+' + [regex]::Escape($name) + '$') }
    $expected = ($line -split '\s+')[0]
    if (!$expected -or (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) {
        throw 'The Node.js runtime archive failed its SHA-256 verification.'
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $cache.FullName -Force
} finally {
    Pop-Location
}
