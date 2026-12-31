# Build dist\AutoBangumi.exe. Requires uv, Node.js and pnpm; Docker is not used.
# Usage: powershell -ExecutionPolicy Bypass -File windows\build.ps1 [-Version 4.0.2]
param([string]$Version = "")
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$Root = (Resolve-Path "$PSScriptRoot\..").Path
Set-Location $Root

if (-not $Version) {
    $Version = (Select-String -Path backend\pyproject.toml -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
}

Push-Location webui
pnpm install --frozen-lockfile
if ($LASTEXITCODE) { throw "pnpm install failed" }
pnpm build
if ($LASTEXITCODE) { throw "pnpm build failed" }
Pop-Location

$VersionFile = "backend\src\module\__version__.py"
Set-Content -Path $VersionFile -Value "VERSION='$Version'" -Encoding ascii
try {
    uv run --project backend --frozen --no-dev --with pyinstaller==6.22.3 `
        pyinstaller --noconfirm --clean --distpath dist --workpath build `
        windows\AutoBangumi.spec
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
} finally {
    Remove-Item $VersionFile
}
Get-Item dist\AutoBangumi.exe
