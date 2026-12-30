# End-to-end tests of the Desktop IDE on Windows: builds aura_hostd, then runs
# aura_client/integration_test/ against the real app.
#
# The run is isolated from your own AURA install: APPDATA (the daemon's config and its
# control.json) and git's global config point into a new sandbox folder, and the test keeps the
# app's database, keys and preferences there too. Screenshots and the daemon log are left in
# <sandbox>\artifacts.
#
# Usage:
#   .\scripts\e2e_desktop_ide.ps1
#   .\scripts\e2e_desktop_ide.ps1 -SandboxParent D:\e2e -Name "Source Control"

param(
  [string]$SandboxParent = (Join-Path $env:TEMP "aura-ide-e2e"),
  # Only the journeys whose name contains this.
  [string]$Name = "",
  [int]$BackendPort = 47653,
  # One file per run: on Windows a second test file cannot start the app in the same run.
  [string]$TestFile = "desktop_ide_e2e_test.dart",
  # A daemon already built, such as the one inside an installer. Default: build this checkout's.
  [string]$HostdExe = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$ClientDir = Join-Path $RepoRoot "aura_client"
$HostdDir = Join-Path $RepoRoot "aura_hostd"

# A Windows build needs several GB of commit. Without it the Dart VM dies with
# "Could not start thread", which says nothing about the cause. A rebuild needs less.
$built = Test-Path (Join-Path $ClientDir "build\windows\x64\runner\Debug\aura_client.exe")
$needMB = if ($built) { 2500 } else { 4096 }
$freeCommitMB = [int]((Get-CimInstance Win32_OperatingSystem).FreeVirtualMemory / 1024)
if ($freeCommitMB -lt $needMB) {
  throw "Only $freeCommitMB MB of memory commit is free; at least $needMB MB is needed. Close some programs (or enlarge the page file) and run again."
}

$Sandbox = Join-Path $SandboxParent (Get-Date -Format "yyyyMMdd-HHmmss")
$AppData = Join-Path $Sandbox "appdata"
New-Item -ItemType Directory -Force -Path $AppData, (Join-Path $Sandbox "artifacts"), (Join-Path $Sandbox "bin") | Out-Null

$GitConfig = Join-Path $Sandbox "gitconfig"
Set-Content -Path $GitConfig -Encoding ascii -Value "[user]`n`tname = AURA E2E`n`temail = e2e@example.test`n[core]`n`tautocrlf = false`n"

# From here on, success is the exit code. Windows PowerShell 5.1 turns any stderr line of a
# redirected native command into an error, and under "Stop" the build's own progress notes
# ("Nuget.exe not found, trying to download") would end the run before a single test.
$ErrorActionPreference = "Continue"
if (-not $HostdExe) {
  $HostdExe = Join-Path $Sandbox "bin\aura_hostd.exe"
  Push-Location $HostdDir
  try {
    dart pub get
    if ($LASTEXITCODE -ne 0) { throw "dart pub get failed for aura_hostd" }
    dart compile exe bin/aura_hostd.dart -o $HostdExe
    if ($LASTEXITCODE -ne 0) { throw "building aura_hostd failed" }
  } finally {
    Pop-Location
  }
}

$testArgs = @(
  # The sandbox's empty APPDATA hides any analytics opt-out you have set.
  "--suppress-analytics",
  "test","integration_test/$TestFile", "-d", "windows",
  "--reporter", "expanded",
  "--dart-define=E2E_SANDBOX=$Sandbox",
  "--dart-define=E2E_HOSTD_EXE=$HostdExe",
  "--dart-define=E2E_BACKEND_PORT=$BackendPort",
  "--dart-define=BACKEND_URL=http://127.0.0.1:$BackendPort"
)
if ($Name) { $testArgs += @("--plain-name", $Name) }

$savedAppData = $env:APPDATA
$savedGitConfig = $env:GIT_CONFIG_GLOBAL
$savedTemp = $env:TEMP
$savedTmp = $env:TMP
Push-Location $ClientDir
try {
  $env:APPDATA = $AppData
  $env:GIT_CONFIG_GLOBAL = $GitConfig
  # The compiler writes large temporary files. Keep them with the sandbox, not on the system
  # drive, which may have little room ("MSB6003 ... not enough space on the disk").
  $env:TEMP = $env:TMP = (New-Item -ItemType Directory -Force -Path (Join-Path $Sandbox "temp")).FullName
  flutter @testArgs
  $result = $LASTEXITCODE
} finally {
  $env:APPDATA = $savedAppData
  $env:GIT_CONFIG_GLOBAL = $savedGitConfig
  $env:TEMP = $savedTemp
  $env:TMP = $savedTmp
  Pop-Location
}

Write-Host "Sandbox and artifacts: $Sandbox"
exit $result
