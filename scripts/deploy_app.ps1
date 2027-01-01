<#
.SYNOPSIS
  Publishes one AURA release for both apps: pulls origin main, builds the phone app and the Windows
  desktop app, signs them, and puts them on GitHub Releases. Installed apps then update themselves.

.DESCRIPTION
  Steps: check this PC -> pull origin main -> check the live server runs main's server code ->
  build both apps -> check and sign the files -> publish. Nothing reaches anyone before the last
  step, and if either app fails to build, neither is published.
  Guide: docs/guides/app-updates.md. Everything is in scripts/deploy_app_lib.ps1.

.PARAMETER Setup            First time on this PC: create the two keys (phone app key, update key).
.PARAMETER Keystore         With -Setup: use this existing phone keystore instead of creating one.
.PARAMETER KeyAlias         With -Setup: the key's alias in the keystore (default aura-upload).
.PARAMETER PreflightOnly    Check this PC, list everything that is missing, change nothing.
.PARAMETER Only             Publish only one app: phone or desktop (default: both).
.PARAMETER Version          Version to publish, like 3.1.0 (default: picked for you).
.PARAMETER Notes            One line about what changed (default: the merged pull requests' titles).
.PARAMETER NoRelease        Build and check, but publish nothing.
.PARAMETER NoWebsite        Do not refresh the Windows installer on the website.
.PARAMETER Rollback         Put the desktop app back to this earlier build number. Phones cannot go back.
.PARAMETER Clean            Run flutter clean first (slower).
.PARAMETER SkipServerCheck  Publish even if the live server does not run main's server code yet.
.PARAMETER AnyFlutter       Build with a Flutter version other than the one CI tests.
.PARAMETER FlutterDir       Folder of the Flutter SDK to use (remembered after the first time).
.PARAMETER AppBaseUrl       Web app address for browser sign-in (default: the repository variable APP_BASE_URL).
.PARAMETER BackendUrl       Server the apps talk to.
.PARAMETER MinFreeGb        Free space needed on each drive the build writes to (default 8).

.EXAMPLE
  .\deploy_app.ps1 -PreflightOnly
.EXAMPLE
  .\deploy_app.ps1 -Setup
.EXAMPLE
  .\deploy_app.ps1
#>
[CmdletBinding()]
param(
  [switch]$Setup,
  [string]$Keystore = '',
  [string]$KeyAlias = 'aura-upload',
  [switch]$PreflightOnly,
  [ValidateSet('both', 'phone', 'desktop')]
  [string]$Only = 'both',
  [string]$Version = '',
  [string]$Notes = '',
  [switch]$NoRelease,
  [switch]$NoWebsite,
  [int]$Rollback = 0,
  [switch]$Clean,
  [switch]$SkipServerCheck,
  [switch]$AnyFlutter,
  [string]$FlutterDir = '',
  [string]$AppBaseUrl = '',
  [string]$BackendUrl = 'https://aura-api.aureon-ai.tech',
  [int]$MinFreeGb = 8
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'deploy_app_lib.ps1')

if ($env:OS -ne 'Windows_NT') {
  Write-Host 'ERROR: deploy_app builds the Windows app, so it runs on Windows only.' -ForegroundColor Red
  exit 1
}

# git and gh answer in UTF-8; without this, Windows PowerShell garbles anything but plain English.
try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { }
$env:GH_NO_UPDATE_NOTIFIER = '1'

$options = @{
  Setup = [bool]$Setup; Keystore = $Keystore; KeyAlias = $KeyAlias; PreflightOnly = [bool]$PreflightOnly
  Only = $Only; Version = $Version; Notes = $Notes; NoRelease = [bool]$NoRelease; NoWebsite = [bool]$NoWebsite
  Rollback = $Rollback; Clean = [bool]$Clean; SkipServerCheck = [bool]$SkipServerCheck; AnyFlutter = [bool]$AnyFlutter
  FlutterDir = $FlutterDir; AppBaseUrl = $AppBaseUrl; BackendUrl = $BackendUrl; MinFreeGb = $MinFreeGb
  Restart = $false
}
try {
  Invoke-AuraDeploy -Root (Split-Path -Parent $PSScriptRoot) -Options $options
} catch {
  Write-Host ("`nERROR: " + $_.Exception.Message) -ForegroundColor Red
  exit 1
}
if ($options.Restart) {
  # The pull changed this script: run the new one, which finds nothing more to pull.
  & $PSCommandPath @PSBoundParameters
  exit $LASTEXITCODE
}
exit 0
