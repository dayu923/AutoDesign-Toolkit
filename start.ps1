$ErrorActionPreference = 'Stop'
if (-not $env:AUTODESIGN_HOME) { $env:AUTODESIGN_HOME = Join-Path $env:LOCALAPPDATA 'AutoDesign-3D' }
$homeDir = $env:AUTODESIGN_HOME
if (-not [IO.Path]::IsPathRooted($homeDir)) { throw 'AUTODESIGN_HOME must be absolute' }
New-Item -ItemType Directory -Path $homeDir -Force | Out-Null
$uv = Join-Path $homeDir 'uv-0.12.6.exe'
if (-not (Test-Path -LiteralPath $uv)) {
    $candidate = Get-Command uv.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($candidate -and ((& $candidate.Source --version) -match '^uv 0\.12\.6( |$)')) {
        $uv = $candidate.Source
    } else {
        if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Windows x64 required' }
        $tempDir = Join-Path $homeDir ([guid]::NewGuid().ToString())
        New-Item -ItemType Directory -Path $tempDir | Out-Null
        try {
            $archive = Join-Path $tempDir 'uv.zip'
            Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 -Uri 'https://github.com/astral-sh/uv/releases/download/0.12.6/uv-x86_64-pc-windows-msvc.zip' -OutFile $archive
            if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne 'df7cb9f243eae1621400d4fcf5b1b3d90f20e264ece91b64deb3b0078abca6ef') { throw 'uv SHA256 mismatch' }
            Expand-Archive -LiteralPath $archive -DestinationPath $tempDir
            Move-Item -LiteralPath (Join-Path $tempDir 'uv.exe') -Destination $uv
        } finally { Remove-Item -LiteralPath $tempDir -Recurse -Force }
    }
}
$env:UV_PROJECT_ENVIRONMENT = Join-Path $homeDir 'python312'
& $uv sync --no-config --project $PSScriptRoot --frozen --no-install-project --no-build --extra live --python 3.12
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $env:UV_PROJECT_ENVIRONMENT 'Scripts/python.exe') -I -B (Join-Path $PSScriptRoot 'start.py') @args
exit $LASTEXITCODE
