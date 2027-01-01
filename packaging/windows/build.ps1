<#
.SYNOPSIS
  Builds the Windows app: Kloopy.exe (PyInstaller folder) and Kloopy-Setup-<version>.exe.

.DESCRIPTION
  Run from anywhere in a Kloopy checkout on Windows 10/11 (x64):

      powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1

  Steps: a clean virtual environment in packaging\windows\build\venv with the app's
  requirements and PyInstaller; the tests (offscreen); the icon; PyInstaller; a smoke test
  of the frozen app (kloopy-cli.exe --help); then Inno Setup if it is installed.
  Output: packaging\windows\build\dist\Kloopy\ and packaging\windows\build\installer\.

.PARAMETER Python
  Python 3.10+ to build with (default: the "py -3.12" launcher, else python on PATH).
.PARAMETER SkipTests
  Don't run the test suite first.
.PARAMETER SkipInstaller
  Only build the app folder, no Kloopy-Setup.exe.
.PARAMETER InstallTools
  Install missing build tools with winget first (Python 3.12, Inno Setup 6).
#>
[CmdletBinding()]
param(
    [string]$Python = "",
    [switch]$SkipTests,
    [switch]$SkipInstaller,
    [switch]$InstallTools
)

$ErrorActionPreference = "Stop"
$Here = $PSScriptRoot
$Repo = (Resolve-Path (Join-Path $Here "..\..")).Path
$Build = Join-Path $Here "build"
$Venv = Join-Path $Build "venv"
$Py = Join-Path $Venv "Scripts\python.exe"

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe $($Arguments -join ' ') failed (exit $LASTEXITCODE)" }
}
function Find-Iscc {
    $cmd = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($base in @((Join-Path $env:LOCALAPPDATA "Programs"), ${env:ProgramFiles(x86)}, $env:ProgramFiles)) {
        if (-not $base) { continue }
        $p = Join-Path $base "Inno Setup 6\ISCC.exe"
        if (Test-Path $p) { return $p }
    }
    return $null
}

if ($InstallTools) {
    Write-Step "Installing build tools with winget"
    winget install --id Python.Python.3.12 -e --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
    if (-not (Find-Iscc)) {
        winget install --id JRSoftware.InnoSetup -e --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
    }
}

# --- Python -------------------------------------------------------------------------
if (-not $Python) {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    $userPy = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
    if ($launcher) { $Python = "py"; $pyArgs = @("-3.12") }
    elseif (Test-Path $userPy) { $Python = $userPy; $pyArgs = @() }
    else { $Python = "python"; $pyArgs = @() }
} else { $pyArgs = @() }

$version = (Select-String -Path (Join-Path $Repo "kloopy\kloopy\__init__.py") -Pattern '__version__\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Write-Step "Kloopy $version from $Repo"

if (-not (Test-Path $Py)) {
    Write-Step "Creating the build environment"
    New-Item -ItemType Directory -Force $Build | Out-Null
    Invoke-Checked $Python ($pyArgs + @("-m", "venv", $Venv))
}
Write-Step "Installing requirements and PyInstaller (exact versions, hash-checked)"
Invoke-Checked $Py @("-m", "pip", "install", "--quiet", "--require-hashes", "-r", (Join-Path $Repo "packaging\requirements\windows.txt"))

# --- Tests --------------------------------------------------------------------------
if (-not $SkipTests) {
    Write-Step "Running the tests"
    $env:QT_QPA_PLATFORM = "offscreen"
    Push-Location (Join-Path $Repo "kloopy")
    try { Invoke-Checked $Py @("-m", "unittest", "discover", "-s", "tests") }
    finally { Pop-Location; Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue }
}

# --- Icon and version resource --------------------------------------------------------
Write-Step "Rendering the icon"
$ico = Join-Path $Build "kloopy.ico"
Invoke-Checked $Py @((Join-Path $Here "make_icon.py"), $ico)

$parts = ($version -split '[^\d]+' | Where-Object { $_ -ne "" } | Select-Object -First 4)
while ($parts.Count -lt 4) { $parts += "0" }
$vt = ($parts -join ", ")
$versionFile = Join-Path $Build "version_info.txt"
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($vt), prodvers=($vt), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Kloopy project'),
      StringStruct('FileDescription', 'Kloopy - Ploopy trackball configurator'),
      StringStruct('FileVersion', '$version'),
      StringStruct('ProductName', 'Kloopy'),
      StringStruct('ProductVersion', '$version'),
      StringStruct('LegalCopyright', 'GPL-2.0-or-later')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Out-File -Encoding utf8 $versionFile

# --- PyInstaller --------------------------------------------------------------------
Write-Step "Building the app with PyInstaller"
$env:KLOOPY_ICON = $ico
$env:KLOOPY_VERSION_FILE = $versionFile
try {
    Invoke-Checked $Py @("-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", (Join-Path $Build "dist"), "--workpath", (Join-Path $Build "work"),
        (Join-Path $Here "kloopy.spec"))
} finally {
    Remove-Item Env:KLOOPY_ICON, Env:KLOOPY_VERSION_FILE -ErrorAction SilentlyContinue
}
$appDir = Join-Path $Build "dist\Kloopy"

Write-Step "Smoke test of the frozen app"
Invoke-Checked (Join-Path $appDir "kloopy-cli.exe") @("--help") | Out-Null
# Window, gesture guide and data with a simulated trackball: first with its output, then as people start it
Invoke-Checked (Join-Path $appDir "kloopy-cli.exe") @("--selftest")
$windowed = Start-Process (Join-Path $appDir "Kloopy.exe") -ArgumentList "--selftest" -PassThru
if (-not $windowed.WaitForExit(180000)) { $windowed.Kill(); throw "Kloopy.exe --selftest hangs" }
if ($windowed.ExitCode -ne 0) { throw "Kloopy.exe --selftest failed (exit code $($windowed.ExitCode))" }
foreach ($f in @("_internal\firmware\targets.json", "_internal\firmware\variants.json",
                 "_internal\firmware\prebuilt\README.md",
                 "_internal\firmware\prebuilt\SHA256SUMS",
                 "_internal\kloopy\data\collection.json", "_internal\kloopy\data\presets.json",
                 "_internal\kloopy\data\help\settings.md", "_internal\kloopy\data\help\troubleshooting.md",
                 "_internal\LICENSE", "_internal\LICENSES", "_internal\THIRD_PARTY_NOTICES.md")) {
    if (-not (Test-Path (Join-Path $appDir $f))) { throw "Missing from the bundle: $f" }
}
# Every ready-made firmware (prebuilt\<variant>\*.uf2) must be listed in SHA256SUMS and match it,
# as the app checks before flashing. (Fingerprints: python -m kloopy.firmware_variants check.)
$prebuilt = Join-Path $appDir "_internal\firmware\prebuilt"
$sums = @{}
foreach ($line in Get-Content (Join-Path $prebuilt "SHA256SUMS")) {
    if ($line -match '^([0-9a-fA-F]{64})\s+\*?(.+)$') { $sums[$Matches[2].Trim().Replace('/', '\')] = $Matches[1].ToLower() }
}
$uf2s = @(Get-ChildItem $prebuilt -Recurse -Filter *.uf2)
if ($uf2s.Count -eq 0) { throw "No ready-made firmware in the bundle: $prebuilt" }
foreach ($u in $uf2s) {
    $rel = $u.FullName.Substring($prebuilt.Length + 1)
    if ($rel -notlike "*\*") { throw "Ready-made firmware outside a variant folder: $rel" }
    if (-not $sums.ContainsKey($rel)) { throw "Not in SHA256SUMS: $rel" }
    if ((Get-FileHash $u.FullName -Algorithm SHA256).Hash.ToLower() -ne $sums[$rel]) { throw "SHA256 mismatch: $rel" }
}
foreach ($rel in $sums.Keys) {
    if (-not (Test-Path (Join-Path $prebuilt $rel))) { throw "Listed in SHA256SUMS but missing: $rel" }
}
Write-Host "    Ready-made firmware: $($uf2s.Count) files match SHA256SUMS"
$size = [math]::Round(((Get-ChildItem $appDir -Recurse | Measure-Object Length -Sum).Sum) / 1MB)
Write-Host "    App folder: $appDir ($size MB)"

# --- Installer ----------------------------------------------------------------------
if ($SkipInstaller) { Write-Step "Done (installer skipped)"; exit 0 }
$iscc = Find-Iscc
if (-not $iscc) {
    Write-Warning "Inno Setup 6 not found; skipping Kloopy-Setup.exe. Install it with -InstallTools or: winget install JRSoftware.InnoSetup"
    exit 0
}
Write-Step "Building the installer with Inno Setup"
Push-Location $Here
try {
    Invoke-Checked $iscc @("/Q", "/DAppVersion=$version", "/DSourceDir=$appDir",
        "/DOutputDir=$(Join-Path $Build 'installer')", "kloopy.iss")
} finally { Pop-Location }
$setup = Join-Path $Build "installer\Kloopy-Setup-$version.exe"
Write-Step "Done: $setup"
