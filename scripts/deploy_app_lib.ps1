# What scripts/deploy_app.ps1 does, as functions, so scripts/tests/deploy_app.tests.ps1 can run the
# same code with stand-ins for the build tools.
#
# Written for Windows PowerShell 5.1 (what Windows ships) and PowerShell 7: ASCII only, no 7-only syntax.
# Keys live in %USERPROFILE%\.aura-release, never in the repository. Passwords and the update key are
# handed to tools through environment variables, never on a command line, and are cleared at the end.

$script:AuraRepo = 'AUREON-Technology/AURA-AI'
$script:AuraFlutterVersion = '3.44.6'   # client-ci.yml's pin
$script:AuraFirstBuild = 2000
$script:AuraVersionPattern = '^\d+\.\d+\.\d+$'
$script:AuraTransientBuildErrors = 'PathExistsException|impellerc failure|errno = 183|Could not write file'

function Write-Step([string]$Text) { Write-Host "`n=== $Text ===" -ForegroundColor Cyan }
function Write-Caution([string]$Text) { Write-Host "NOTE: $Text" -ForegroundColor Yellow }

# ------------------------------------------------------------------ running programs

# Runs a program and returns its exit code and output lines. Judged by the exit code only: git and
# gh write progress to stderr, which Windows PowerShell would otherwise turn into an error.
function Invoke-Tool {
  param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [string[]]$Arguments = @(),
    [string]$WorkDir = '',
    [string]$Log = '',
    [switch]$Show
  )
  $saved = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  if ($WorkDir) { Push-Location -LiteralPath $WorkDir }
  try {
    $lines = @(& $Exe @Arguments 2>&1 | ForEach-Object {
        $line = "$_"
        if ($Log) { Add-Content -LiteralPath $Log -Value $line -Encoding UTF8 }
        if ($Show) { Write-Host $line }
        $line
      })
    $code = $LASTEXITCODE
  } finally {
    if ($WorkDir) { Pop-Location }
    $ErrorActionPreference = $saved
  }
  return [pscustomobject]@{ Code = $code; Lines = $lines; Text = ($lines -join "`n") }
}

function Invoke-Checked {
  param([string]$What, [string]$Exe, [string[]]$Arguments = @(), [string]$WorkDir = '', [string]$Log = '', [switch]$Show)
  $result = Invoke-Tool -Exe $Exe -Arguments $Arguments -WorkDir $WorkDir -Log $Log -Show:$Show
  if ($result.Code -ne 0) {
    $tail = ($result.Lines | Select-Object -Last 15) -join "`n  "
    throw "$What failed (exit code $($result.Code)).`n  $tail"
  }
  return $result
}

function Invoke-Git([string]$Root, [string[]]$Arguments) { Invoke-Tool -Exe 'git' -Arguments (@('-C', $Root) + $Arguments) }
function Invoke-Gh([string[]]$Arguments) { Invoke-Tool -Exe 'gh' -Arguments $Arguments }

# The text of a URL, or $null. curl ships with Windows 10 and later.
function Get-UrlText([string]$Url) {
  $result = Invoke-Tool -Exe 'curl.exe' -Arguments @('-sSL', '--max-time', '30', $Url)
  if ($result.Code -ne 0) { return $null }
  return $result.Text
}

function Save-Url([string]$Url, [string]$Path) {
  return (Invoke-Tool -Exe 'curl.exe' -Arguments @('-fsSL', '--max-time', '60', '-o', $Path, $Url)).Code -eq 0
}

# ------------------------------------------------------------------ numbers and names

function Compare-AuraVersion([string]$Left, [string]$Right) { return ([version]$Left).CompareTo([version]$Right) }

# One counter for both apps, and for release-train.yml's manual builds: one above every build-<N>
# release there is, drafts included. Android compares it, so it must only ever go up.
function Get-NextBuildNumber([string[]]$Tags, [int]$Floor = $script:AuraFirstBuild) {
  $highest = $Floor - 1
  foreach ($tag in $Tags) {
    if ($tag -match '^build-(\d+)$' -and [int]$Matches[1] -gt $highest) { $highest = [int]$Matches[1] }
  }
  return $highest + 1
}

# The version people see: pubspec's when it was raised above the last release, else the last
# release's with the patch number up by one. Before the first release, pubspec's version with the patch up by one,
# because copies installed by hand already say pubspec's version.
function Get-NextVersion([string]$Pubspec, [string]$LastReleased) {
  if ($LastReleased -and (Compare-AuraVersion $Pubspec $LastReleased) -gt 0) { return $Pubspec }
  $base = if ($LastReleased) { [version]$LastReleased } else { [version]$Pubspec }
  return '{0}.{1}.{2}' -f $base.Major, $base.Minor, ($base.Build + 1)
}

function Read-PubspecVersion([string]$Path) {
  foreach ($line in Get-Content -LiteralPath $Path) {
    if ($line -match '^version:\s*(\d+\.\d+\.\d+)') { return $Matches[1] }
  }
  throw "No 'version: x.y.z' line in $Path."
}

# The build-<N> releases, oldest first. Released is false for drafts and for release-train.yml's trial
# builds: those only count for numbering.
function Get-AuraReleases {
  $result = Invoke-Gh @('api', "repos/$script:AuraRepo/releases?per_page=100")
  if ($result.Code -ne 0) { throw "Could not read the releases on GitHub: $($result.Text)" }
  $found = @()
  $parsed = $result.Text | ConvertFrom-Json
  foreach ($release in $parsed) {
    if ("$($release.tag_name)" -notmatch '^build-(\d+)$') { continue }
    $build = [int]$Matches[1]
    $version = if ("$($release.name)" -match '^AURA (\d+\.\d+\.\d+) build') { $Matches[1] } else { '' }
    $found += [pscustomobject]@{
      Tag = "$($release.tag_name)"; Build = $build; Version = $version; Released = -not ($release.draft -or $release.prerelease)
      Commit = "$($release.target_commitish)"; Body = "$($release.body)"
    }
  }
  return @($found | Sort-Object Build)
}

# "What changed": the titles of the pull requests merged since the last release.
function Get-ChangeList([string]$Root, [string]$SinceCommit) {
  $range = 'HEAD'
  if ($SinceCommit -match '^[0-9a-f]{40}$' -and (Invoke-Git $Root @('cat-file', '-e', $SinceCommit)).Code -eq 0) { $range = "$SinceCommit..HEAD" }
  $log = Invoke-Git $Root @('log', '--first-parent', '--max-count=30', '--format=%x1e%s%x1f%b', $range)
  $titles = @()
  foreach ($entry in ($log.Text -split [char]0x1e)) {
    $parts = $entry -split [char]0x1f
    $subject = $parts[0].Trim()
    if (-not $subject) { continue }
    if ($subject -match '^Merge pull request (#\d+)' -and $parts.Count -gt 1) {
      $number = $Matches[1]
      $title = @($parts[1] -split "`n" | Where-Object { $_.Trim() }) | Select-Object -First 1
      if ($title) { $subject = "$($title.Trim()) ($number)" }
    }
    $titles += "- $subject"
  }
  return $titles
}

# ------------------------------------------------------------------ keys on this PC

function Get-ReleaseHome { return (Join-Path $env:USERPROFILE '.aura-release') }

function Get-ReleaseSettings {
  $path = Join-Path (Get-ReleaseHome) 'settings.json'
  if (-not (Test-Path -LiteralPath $path)) { return $null }
  $settings = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
  # A folder restored from a backup on another PC still names the old PC's path.
  $here = Join-Path (Get-ReleaseHome) (($settings.keystore -split '[\\/]')[-1])
  if (-not (Test-Path -LiteralPath $settings.keystore) -and (Test-Path -LiteralPath $here)) { $settings.keystore = $here }
  return $settings
}

function Save-ReleaseSettings($Settings) {
  $Settings | ConvertTo-Json | Set-Content -LiteralPath (Join-Path (Get-ReleaseHome) 'settings.json') -Encoding ASCII
}

function ConvertFrom-Secret([securestring]$Secret) {
  $pointer = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($Secret)
  try { return [Runtime.InteropServices.Marshal]::PtrToStringUni($pointer) }
  finally { [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($pointer) }
}

# Only the signed-in Windows account may open the folder.
function Protect-ReleaseHome([string]$Path) {
  $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
  $null = Invoke-Checked 'Restricting the key folder to your account' 'icacls' @($Path, '/inheritance:r', '/grant:r', "*${sid}:(OI)(CI)F")
}

function Read-NewPassword {
  while ($true) {
    $first = Read-Host 'Choose a password for the phone app key (at least 8 characters)' -AsSecureString
    $again = Read-Host 'Type it again' -AsSecureString
    $one = ConvertFrom-Secret $first
    if ($one.Length -lt 8) { Write-Caution 'Too short.'; continue }
    if ($one -cne (ConvertFrom-Secret $again)) { Write-Caution 'The two do not match.'; continue }
    return $first
  }
}

# SHA-1 and SHA-256 fingerprints of the phone key. The password is in the environment.
function Get-KeystoreFingerprints([string]$Keytool, [string]$Keystore, [string]$Alias) {
  $listed = Invoke-Checked 'Reading the phone app key' $Keytool @('-J-Duser.language=en', '-list', '-v', '-keystore', $Keystore,
    '-alias', $Alias, '-storepass:env', 'AURA_RELEASE_STORE_PASSWORD')
  $sha1 = if ($listed.Text -match 'SHA-?1:\s*([0-9A-Fa-f:]{59})') { $Matches[1].ToUpper() } else { '' }
  $sha256 = if ($listed.Text -match 'SHA-?256:\s*([0-9A-Fa-f:]{95})') { $Matches[1].ToUpper() } else { '' }
  if (-not $sha256) { throw 'keytool did not print the key''s SHA-256 fingerprint.' }
  return [pscustomobject]@{ Sha1 = $sha1; Sha256 = $sha256 }
}

# The phone key's password. Windows encrypts it for this account on this PC, so after restoring a backup
# elsewhere it is asked for once.
function Get-KeyPassword($Context) {
  $settings = $Context.Settings
  try { return (ConvertFrom-Secret (ConvertTo-SecureString $settings.password -ErrorAction Stop)) } catch { }
  $secret = Read-Host 'Password of your phone app key' -AsSecureString
  $password = ConvertFrom-Secret $secret
  $env:AURA_RELEASE_STORE_PASSWORD = $password
  if ((Get-KeystoreFingerprints $Context.Tools.Keytool $settings.keystore $settings.keyAlias).Sha256 -ne $settings.certificateSha256) { throw 'That keystore does not hold your phone app key.' }
  $settings.password = ConvertFrom-SecureString $secret
  Save-ReleaseSettings $settings
  return $password
}

function Set-SigningEnvironment($Context) {
  $Settings = $Context.Settings
  $env:AURA_RELEASE_STORE_FILE = $Settings.keystore
  $env:AURA_RELEASE_KEY_ALIAS = $Settings.keyAlias
  $password = Get-KeyPassword $Context
  $env:AURA_RELEASE_STORE_PASSWORD = $password
  $env:AURA_RELEASE_KEY_PASSWORD = $password
  $env:AURA_REQUIRE_RELEASE_SIGNING = 'true'
}

function Clear-SigningEnvironment {
  foreach ($name in 'AURA_RELEASE_STORE_FILE', 'AURA_RELEASE_KEY_ALIAS', 'AURA_RELEASE_STORE_PASSWORD',
    'AURA_RELEASE_KEY_PASSWORD', 'AURA_REQUIRE_RELEASE_SIGNING', 'DESKTOP_UPDATE_SIGNING_KEY') {
    Remove-Item -Path "Env:$name" -ErrorAction SilentlyContinue
  }
}

# scripts/desktop_update_manifest.py in its own Python environment, with hash-checked packages.
function Get-ManifestPython([string]$Root, [string]$Python) {
  $venv = Join-Path (Get-ReleaseHome) 'venv'
  $exe = Join-Path $venv 'Scripts\python.exe'
  $lock = Join-Path $Root 'deploy\ci\desktop-signing.lock'
  $stamp = Join-Path $venv 'lock.sha256'
  $hash = (Get-FileHash -LiteralPath $lock -Algorithm SHA256).Hash
  if ((Test-Path -LiteralPath $exe) -and (Test-Path -LiteralPath $stamp) -and (Get-Content -LiteralPath $stamp -Raw).Trim() -eq $hash) { return $exe }
  $null = Invoke-Checked 'Creating the signing tool''s Python environment' $Python @('-m', 'venv', $venv)
  $null = Invoke-Checked 'Installing the signing library' $exe @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check',
    '--require-hashes', '--only-binary=:all:', '-r', $lock)
  Set-Content -LiteralPath $stamp -Value $hash -Encoding ASCII
  return $exe
}

function Invoke-Manifest($Context, [string[]]$Arguments, [switch]$WithKey) {
  if ($WithKey) { $env:DESKTOP_UPDATE_SIGNING_KEY = (Get-Content -LiteralPath (Join-Path (Get-ReleaseHome) 'update-signing-key.txt') -Raw).Trim() }
  try {
    return (Invoke-Checked 'The update signing tool' $Context.ManifestPython (@((Join-Path $Context.Root 'scripts\desktop_update_manifest.py')) + $Arguments))
  } finally { Remove-Item -Path Env:DESKTOP_UPDATE_SIGNING_KEY -ErrorAction SilentlyContinue }
}

function New-ReleaseKeys($Context) {
  $options = $Context.Options
  $tools = $Context.Tools
  $folder = Get-ReleaseHome
  if (Get-ReleaseSettings) {
    throw "Your keys already exist in $folder. Making new ones would stop every installed AURA from updating, so nothing was changed."
  }
  $keyFile = Join-Path $folder 'update-signing-key.txt'
  $store = Join-Path $folder 'aura-upload.jks'
  foreach ($left in $keyFile, $store) {
    if (Test-Path -LiteralPath $left) { throw "$left is left from an earlier setup that did not finish. If no release was ever published with it, move that file away and run -Setup again." }
  }
  Write-Step 'Creating your two keys'
  New-Item -ItemType Directory -Force -Path $folder | Out-Null
  Protect-ReleaseHome $folder
  $Context.ManifestPython = Get-ManifestPython $Context.Root $tools.Python

  $existing = "$($options.Keystore)"
  if ($existing) {
    if (-not (Test-Path -LiteralPath $existing)) { throw "There is no keystore at $existing." }
    $secret = Read-Host 'Password of that keystore' -AsSecureString
    $store = (Resolve-Path -LiteralPath $existing).Path
  } else {
    $secret = Read-NewPassword
  }
  try {
    $env:AURA_RELEASE_STORE_PASSWORD = ConvertFrom-Secret $secret
    if (-not $existing) {
      $null = Invoke-Checked 'Creating the phone app key' $tools.Keytool @('-genkeypair', '-keystore', $store, '-storetype', 'PKCS12',
        '-keyalg', 'RSA', '-keysize', '4096', '-validity', '10000', '-alias', $options.KeyAlias,
        '-dname', 'CN=AURA AI, O=AUREON Technology', '-storepass:env', 'AURA_RELEASE_STORE_PASSWORD', '-keypass:env', 'AURA_RELEASE_STORE_PASSWORD')
    }
    $prints = Get-KeystoreFingerprints $tools.Keytool $store $options.KeyAlias

    $seed = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($seed) } finally { $random.Dispose() }
    Set-Content -LiteralPath $keyFile -Value ([Convert]::ToBase64String($seed)) -Encoding ASCII
    $public = (Invoke-Manifest $Context @('public-key') -WithKey).Text.Trim()
    if ($public -notmatch '^[A-Za-z0-9+/]{43}=$') { throw 'The update key''s public half could not be read.' }

    Save-ReleaseSettings ([pscustomobject]@{
        keystore = $store; keyAlias = $options.KeyAlias; password = (ConvertFrom-SecureString $secret)
        publicKey = $public; certificateSha256 = $prints.Sha256; certificateSha1 = $prints.Sha1; flutterDir = $Context.FlutterDir
      })
  } finally { Clear-SigningEnvironment }

  Write-Host "`nYour keys are ready in $folder" -ForegroundColor Green
  Write-Host "`nDo these two things now:"
  Write-Host '  1. Copy that folder to a USB drive, and save the password in your password manager.'
  Write-Host '     If they are lost, everyone has to reinstall AURA by hand.'
  Write-Host '     Never put them in the project, on GitHub or in a chat.'
  if ($existing) { Write-Host "     Your phone keystore stays at $store, so back that up too." }
  Write-Host '  2. In the Firebase console, open Project settings, choose the Android app com.auraai.aura_client,'
  Write-Host '     and use Add fingerprint for both of these (they are public, not secret):'
  Write-Host "       SHA-1    $($prints.Sha1)"
  Write-Host "       SHA-256  $($prints.Sha256)"
}

# ------------------------------------------------------------------ checks

function Find-Program([string[]]$Candidates) {
  foreach ($candidate in $Candidates) {
    if (-not $candidate) { continue }
    if ($candidate -match '[\\/]') {
      if (Test-Path -LiteralPath $candidate) { return $candidate }
    } else {
      $command = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
      if ($command) { return $command.Source }
    }
  }
  return ''
}

# Runs each candidate: Windows ships a python.exe that only opens the Store.
function Find-Python {
  foreach ($candidate in 'py.exe', 'python.exe') {
    $found = Find-Program @($candidate)
    if ($found -and (Invoke-Tool -Exe $found -Arguments @('--version')).Text -match 'Python 3\.(\d+)' -and [int]$Matches[1] -ge 11) { return $found }
  }
  return ''
}

function Join-Optional([string]$Parent, [string]$Child) { if ($Parent) { return (Join-Path $Parent $Child) } else { return '' } }

function Find-AndroidSdk([string]$Root) {
  $fromFile = ''
  $properties = Join-Path $Root 'aura_client\android\local.properties'
  if (Test-Path -LiteralPath $properties) {
    foreach ($line in Get-Content -LiteralPath $properties) {
      if ($line -match '^\s*sdk\.dir\s*=\s*(.+)$') { $fromFile = $Matches[1].Trim().Replace('\\', '\').Replace('\:', ':') }
    }
  }
  foreach ($folder in $env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, $fromFile, (Join-Optional $env:LOCALAPPDATA 'Android\Sdk')) {
    if ($folder -and (Test-Path -LiteralPath $folder)) { return $folder }
  }
  return ''
}

# Where every tool is ('' when missing).
function Find-Tools($Context) {
  $programs86 = ${env:ProgramFiles(x86)}
  $studio = Join-Optional $env:ProgramFiles 'Android\Android Studio\jbr'
  $sdk = Find-AndroidSdk $Context.Root
  $apksigner = ''
  if ($sdk -and (Test-Path -LiteralPath (Join-Path $sdk 'build-tools'))) {
    $newest = Get-ChildItem -LiteralPath (Join-Path $sdk 'build-tools') -Directory |
      Where-Object { $_.Name -match '^\d+\.\d+\.\d+$' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'apksigner.bat')) } |
      Sort-Object { [version]$_.Name } | Select-Object -Last 1
    if ($newest) { $apksigner = Join-Path $newest.FullName 'apksigner.bat' }
  }
  $javaHome = ''
  foreach ($folder in $env:JAVA_HOME, $studio) { if ($folder -and (Test-Path -LiteralPath (Join-Path $folder 'bin\keytool.exe'))) { $javaHome = $folder; break } }
  $visualStudio = ''
  $vswhere = Join-Optional $programs86 'Microsoft Visual Studio\Installer\vswhere.exe'
  if ($vswhere -and (Test-Path -LiteralPath $vswhere)) {
    $visualStudio = (Invoke-Tool -Exe $vswhere -Arguments @('-latest', '-products', '*', '-requires',
        'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath')).Text.Trim()
  }
  return [pscustomobject]@{
    Git = Find-Program @('git.exe')
    Gh = Find-Program @('gh.exe')
    Curl = Find-Program @('curl.exe')
    Python = Find-Python
    Flutter = Find-Program @((Join-Optional $Context.FlutterDir 'bin\flutter.bat'), 'flutter.bat')
    JavaHome = $javaHome
    Keytool = Find-Program @((Join-Optional $javaHome 'bin\keytool.exe'), 'keytool.exe')
    AndroidSdk = $sdk
    Apksigner = $apksigner
    VisualStudio = $visualStudio
    InnoSetup = Find-Program @((Join-Optional $programs86 'Inno Setup 6\ISCC.exe'), (Join-Optional $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
      (Join-Optional $env:ProgramFiles 'Inno Setup 6\ISCC.exe'), 'ISCC.exe')
  }
}

function Get-FlutterVersion([string]$Flutter) {
  $result = Invoke-Tool -Exe $Flutter -Arguments @('--version', '--machine')
  if ($result.Text -match '"frameworkVersion"\s*:\s*"([^"]+)"') { return $Matches[1] }
  return ''
}

function Get-FreeGb([string]$Path) {
  return [math]::Round((New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($Path))).AvailableFreeSpace / 1GB, 1)
}

function Test-OtherFlutterBuild {
  $running = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
      Where-Object { $_.Name -match '^dart' -and $_.CommandLine -match 'flutter_tools' -and $_.CommandLine -match '\sbuild\s' })
  return $running.Count -gt 0
}

# Everything that would stop a release, as sentences that say what to do. Empty means ready.
function Get-Problems($Context) {
  $options = $Context.Options
  $tools = $Context.Tools
  $problems = @()
  if (-not $tools.Git) { $problems += 'Git is missing. Install it: winget install Git.Git' }
  if (-not $tools.Curl) { $problems += 'curl.exe is missing. It is part of Windows 10 and later.' }
  if (-not $tools.Python) { $problems += 'Python 3.11 or later is missing. Install it: winget install Python.Python.3.12' }
  if (-not $tools.Gh) { $problems += 'The GitHub CLI is missing. Install it: winget install GitHub.cli   then sign in: gh auth login' }
  elseif ((Invoke-Gh @('auth', 'status')).Code -ne 0) { $problems += 'The GitHub CLI is not signed in. Run: gh auth login' }
  elseif ((Invoke-Gh @('api', "repos/$script:AuraRepo", '--jq', '.permissions.push')).Text.Trim() -ne 'true') { $problems += "Your GitHub sign-in cannot publish on $script:AuraRepo. Sign in with an account that can: gh auth login" }
  if ($options.Rollback -gt 0) {
    if (-not $Context.Settings) { $problems += 'Your keys are not set up on this PC. Run: .\deploy_app.ps1 -Setup' }
    return $problems
  }

  if (-not $tools.Flutter) {
    $problems += "Flutter $script:AuraFlutterVersion is missing. Get it: git clone -b $script:AuraFlutterVersion --depth 1 https://github.com/flutter/flutter.git C:\flutter-$script:AuraFlutterVersion   then add: -FlutterDir C:\flutter-$script:AuraFlutterVersion"
  } else {
    $version = Get-FlutterVersion $tools.Flutter
    if ($version -ne $script:AuraFlutterVersion) {
      $text = "Flutter $version was found at $($tools.Flutter), but AURA is tested with $script:AuraFlutterVersion."
      if ($options.AnyFlutter) { Write-Caution "$text Building with it because of -AnyFlutter." }
      else { $problems += "$text Get the tested one beside it: git clone -b $script:AuraFlutterVersion --depth 1 https://github.com/flutter/flutter.git C:\flutter-$script:AuraFlutterVersion   then add: -FlutterDir C:\flutter-$script:AuraFlutterVersion" }
    }
  }
  if ($Context.Phone) {
    if (-not $tools.AndroidSdk) { $problems += 'The Android SDK is missing. Install Android Studio and open it once.' }
    elseif (-not $tools.Apksigner) { $problems += 'The Android SDK has no build tools. In Android Studio open SDK Manager, SDK Tools, and add Android SDK Build-Tools.' }
    if (-not $tools.Keytool) { $problems += 'keytool is missing. It comes with Android Studio (or any JDK 17).' }
  }
  if ($Context.Desktop) {
    if (-not $tools.VisualStudio) { $problems += 'Visual Studio''s C++ tools are missing. In the Visual Studio Installer add "Desktop development with C++".' }
    if (-not $tools.InnoSetup) { $problems += 'Inno Setup 6, which makes the installer, is missing. Install it: winget install JRSoftware.InnoSetup' }
  }
  if (-not $Context.Settings) {
    $problems += 'Your keys are not set up on this PC. Run: .\deploy_app.ps1 -Setup'
  } else {
    if (-not (Test-Path -LiteralPath (Join-Path (Get-ReleaseHome) 'update-signing-key.txt'))) { $problems += "The update key is missing from $(Get-ReleaseHome). Restore that folder from your backup." }
    if ($Context.Phone -and -not (Test-Path -LiteralPath $Context.Settings.keystore)) { $problems += "The phone app key is missing: $($Context.Settings.keystore). Restore it from your backup." }
  }
  $drives = @{}
  foreach ($path in $Context.Root, $Context.TempDir, $env:USERPROFILE) { if ($path) { $drives[[IO.Path]::GetPathRoot($path)] = $path } }
  foreach ($drive in $drives.Keys) {
    $free = Get-FreeGb $drives[$drive]
    if ($free -lt $options.MinFreeGb) { $problems += "Drive $drive has $free GB free, and the builds need $($options.MinFreeGb) GB. Free some space." }
  }
  if (Test-OtherFlutterBuild) { $problems += 'Another Flutter build is running. Wait for it to finish, or stop it.' }
  return $problems
}

# A second set of keys must never publish: installed apps would refuse everything it signs.
function Assert-SameKeysAsLastRelease($Context) {
  foreach ($release in ($Context.Releases | Where-Object { $_.Released } | Sort-Object Build -Descending)) {
    if ($release.Body -match 'Phone key SHA-256: `([0-9A-F:]{95})`') {
      if ($Context.Phone -and $Matches[1] -ne $Context.Settings.certificateSha256) {
        throw "The phone app key on this PC is not the one that signed build $($release.Build). Phones would refuse the update. Restore the right keys from your backup."
      }
      break
    }
  }
  $folder = Join-Path $Context.TempDir 'last-release'
  New-Item -ItemType Directory -Force -Path $folder | Out-Null
  foreach ($kind in 'desktop', 'android') {
    $file = Join-Path $folder "$kind-update.json"
    $base = "https://github.com/$script:AuraRepo/releases/download/channel-stable/$kind-update.json"
    if (-not ((Save-Url $base $file) -and (Save-Url "$base.sig" "$file.sig"))) { continue }
    try { $null = Invoke-Manifest $Context @('verify', '--manifest', $file, '--public-key', $Context.Settings.publicKey) }
    catch { throw 'The update key on this PC is not the one that signed the last release. Installed apps would refuse the update. Restore the right keys from your backup.' }
  }
}

# ------------------------------------------------------------------ the release

function Update-FromMain($Context) {
  Write-Step 'Pulling origin main'
  $root = $Context.Root
  $remote = (Invoke-Git $root @('remote', 'get-url', 'origin')).Text.Trim()
  if ($remote -notmatch "[:/]$([regex]::Escape($script:AuraRepo))(\.git)?/?$") { throw "origin is $remote, not $script:AuraRepo. Run this from your AURA project folder." }
  $dirty = @((Invoke-Git $root @('status', '--porcelain', '--untracked-files=no')).Lines | Where-Object { $_ })
  if ($dirty.Count -gt 0) {
    throw ("You have changes that are not committed, so main cannot be pulled safely:`n  " + (($dirty | Select-Object -First 8) -join "`n  ") + "`nCommit or stash them, then run again.")
  }
  $branch = (Invoke-Git $root @('rev-parse', '--abbrev-ref', 'HEAD')).Text.Trim()
  if ($branch -ne 'main') { throw "You are on '$branch'. A release is built from main: git checkout main" }
  $before = (Invoke-Git $root @('rev-parse', 'HEAD')).Text.Trim()
  $fetch = Invoke-Git $root @('fetch', 'origin', '+refs/heads/main:refs/remotes/origin/main')
  if ($fetch.Code -ne 0) { throw "git fetch failed. Check your connection and GitHub sign-in.`n  $($fetch.Text)" }
  # Fast-forward only: never makes a merge commit, and stops when this copy has commits main lacks.
  $merge = Invoke-Git $root @('merge', '--ff-only', 'refs/remotes/origin/main')
  $head = (Invoke-Git $root @('rev-parse', 'HEAD')).Text.Trim()
  $main = (Invoke-Git $root @('rev-parse', 'refs/remotes/origin/main')).Text.Trim()
  if ($merge.Code -ne 0 -or $head -ne $main) { throw 'Your main has commits that origin main does not have. Push or remove them first, so the release is exactly what is on GitHub.' }
  $count = (Invoke-Git $root @('rev-list', '--count', "$before..HEAD")).Text.Trim()
  $Context.Commit = $head
  Write-Host "$count new commit(s), now at $($head.Substring(0, 8))"
  # This script came with the old main; deploy_app.ps1 starts the new one if the pull changed it.
  if ($before -ne $head -and (Invoke-Git $root @('diff', '--quiet', $before, $head, '--', 'deploy_app.ps1', 'scripts/deploy_app.ps1', 'scripts/deploy_app_lib.ps1', 'scripts/desktop_update_manifest.py')).Code -ne 0) {
    Write-Host 'The pull brought a newer deploy_app script. Starting again with it.'
    $Context.Options.Restart = $true
  }
}

function Assert-ServerIsReady($Context) {
  if ($Context.Options.SkipServerCheck) { Write-Caution 'The live server was not checked (-SkipServerCheck).'; return }
  Write-Step 'Checking the live server'
  $text = Get-UrlText "$($Context.Options.BackendUrl)/health/version"
  if ("$text" -notmatch '"git_sha"\s*:\s*"([0-9a-f]{40})"') { throw 'The live server did not say which version it runs. Try again in a few minutes, or add -SkipServerCheck.' }
  $live = $Matches[1]
  if ((Invoke-Git $Context.Root @('merge-base', '--is-ancestor', $live, 'HEAD')).Code -ne 0) { throw "The live server runs $($live.Substring(0, 8)), which is not on main. Check Railway, or add -SkipServerCheck." }
  if ((Invoke-Git $Context.Root @('diff', '--quiet', $live, 'HEAD', '--', 'aura_backend')).Code -ne 0) { throw 'The live server does not run main''s newest server code yet. Wait for Railway to finish, then run again (or add -SkipServerCheck).' }
  Write-Host "Up to date with main (running $($live.Substring(0, 8)))"
}

function Get-AppBaseUrl($Context) {
  if ($Context.Options.AppBaseUrl) { return $Context.Options.AppBaseUrl }
  $result = Invoke-Gh @('api', "repos/$script:AuraRepo/actions/variables/APP_BASE_URL", '--jq', '.value')
  if ($result.Code -eq 0 -and $result.Text.Trim() -match '^https://') { return $result.Text.Trim() }
  Write-Caution 'The repository variable APP_BASE_URL was not found, so the desktop app''s "Continue in your browser" sign-in stays off in this build. Add -AppBaseUrl to turn it on.'
  return ''
}

# A flutter build, retried once after the file-locking failures Windows is known for.
function Invoke-FlutterBuild($Context, [string]$What, [string[]]$Arguments, [string[]]$StaleFolders) {
  $client = Join-Path $Context.Root 'aura_client'
  for ($attempt = 1; $attempt -le 2; $attempt++) {
    foreach ($folder in $StaleFolders) { Remove-Folder (Join-Path $client $folder) }
    $result = Invoke-Tool -Exe $Context.Tools.Flutter -Arguments $Arguments -WorkDir $client -Log $Context.Log -Show
    if ($result.Code -eq 0) { return }
    if ($attempt -eq 1 -and $result.Text -match $script:AuraTransientBuildErrors) { Write-Caution 'Windows held a build file. Clearing it and trying once more.'; Stop-Gradle $Context; continue }
    throw "$What did not build. The full log is $($Context.Log)"
  }
}

function Remove-Folder([string]$Path) {
  for ($i = 1; (Test-Path -LiteralPath $Path); $i++) {
    try { Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop }
    catch { if ($i -ge 3) { throw "Could not clear '$Path'. Something holds it open (antivirus, an IDE). Close it and run again." }; Start-Sleep -Seconds 2 }
  }
}

function Stop-Gradle($Context) {
  $android = Join-Path $Context.Root 'aura_client\android'
  if (Test-Path -LiteralPath (Join-Path $android 'gradlew.bat')) { $null = Invoke-Tool -Exe 'cmd.exe' -Arguments @('/c', 'gradlew.bat --stop') -WorkDir $android }
}

function Get-DartDefines($Context) {
  $defines = @(
    "--dart-define=BACKEND_URL=$($Context.Options.BackendUrl)",
    "--dart-define=AURA_APP_VERSION=$($Context.Version)",
    "--dart-define=AURA_APP_BUILD=$($Context.Build)",
    "--dart-define=AURA_UPDATE_FEED_BASE=$($Context.FeedBase)",
    "--dart-define=AURA_UPDATE_PUBLIC_KEY=$($Context.Settings.publicKey)")
  if ($Context.AppBaseUrl) { $defines += "--dart-define=APP_BASE_URL=$($Context.AppBaseUrl)" }
  return $defines
}

function Build-Phone($Context) {
  Write-Step 'Building the phone app'
  Stop-Gradle $Context
  # One APK for every phone (32 and 64 bit), never --split-per-abi: that changes the build number Android compares.
  Invoke-FlutterBuild $Context 'The phone app' (@('build', 'apk', '--release', '--target-platform', 'android-arm,android-arm64', "--build-name=$($Context.Version)", "--build-number=$($Context.Build)") + (Get-DartDefines $Context)) @(
    'build\app\outputs\flutter-apk', 'build\app\intermediates\flutter\release\flutter_assets')
  $built = Join-Path $Context.Root 'aura_client\build\app\outputs\flutter-apk\app-release.apk'
  Assert-FreshFile $built 5MB $Context.Started
  $signed = Invoke-Checked 'Checking the phone app''s signature' $Context.Tools.Apksigner @('verify', '--print-certs', $built)
  if ($signed.Text -notmatch 'certificate SHA-256 digest:\s*([0-9a-fA-F]{64})') { throw 'The phone app''s signature could not be read.' }
  if ($Matches[1].ToUpper() -ne $Context.Settings.certificateSha256.Replace(':', '')) { throw 'The phone app was signed with another key than yours, so phones would refuse it. Nothing was published.' }
  $Context.Apk = Join-Path $Context.Dist "aura-android-b$($Context.Build).apk"
  Copy-Item -LiteralPath $built -Destination $Context.Apk -Force
}

function Build-Desktop($Context) {
  Write-Step 'Building the desktop app'
  $root = $Context.Root
  $dart = Join-Path (Split-Path -Parent $Context.Tools.Flutter) 'dart.bat'
  $hostd = Join-Path $root 'aura_hostd'
  $null = Invoke-Checked 'Getting the daemon''s packages' $dart @('pub', 'get') -WorkDir $hostd -Log $Context.Log
  New-Item -ItemType Directory -Force -Path (Join-Path $hostd 'build') | Out-Null
  $null = Invoke-Checked 'Building the daemon' $dart @('compile', 'exe', 'bin/aura_hostd.dart', '-o', 'build/aura_hostd.exe',
    "--define=AURA_HOSTD_VERSION=$($Context.Version)", "--define=AURA_HOSTD_BUILD=$($Context.Build)",
    "--define=AURA_UPDATE_FEED_BASE=$($Context.FeedBase)", "--define=AURA_UPDATE_PUBLIC_KEY=$($Context.Settings.publicKey)") -WorkDir $hostd -Log $Context.Log
  $release = Join-Path $root 'aura_client\build\windows\x64\runner\Release'
  Invoke-FlutterBuild $Context 'The desktop app' (@('build', 'windows', '--release', "--build-name=$($Context.Version)", "--build-number=$($Context.Build)") + (Get-DartDefines $Context)) @(
    'build\windows\x64\runner\Release', 'build\flutter_assets')
  Assert-FreshFile (Join-Path $release 'aura_client.exe') 10KB $Context.Started
  Copy-Item -LiteralPath (Join-Path $hostd 'build\aura_hostd.exe') -Destination $release -Force
  # Run with no command it prints its usage and answers 64: proof that it starts on this machine.
  if ((Invoke-Tool -Exe (Join-Path $release 'aura_hostd.exe')).Code -ne 64) { throw 'The daemon in the desktop app does not start. Nothing was published.' }
  $name = "aura-desktop-windows-x64-b$($Context.Build)-setup"
  $null = Invoke-Checked 'Making the installer' $Context.Tools.InnoSetup @("/DAppVersion=$($Context.Version)-b$($Context.Build)", "/DSourceDir=$release",
    "/DOutputDir=$($Context.Dist)", "/F$name", (Join-Path $root 'aura_client\windows\installer\aura.iss')) -Log $Context.Log
  $Context.Installer = Join-Path $Context.Dist "$name.exe"
  Assert-FreshFile $Context.Installer 5MB $Context.Started
}

function Assert-FreshFile([string]$Path, [long]$MinBytes, [datetime]$Since) {
  if (-not (Test-Path -LiteralPath $Path)) { throw "The build did not produce $Path." }
  $file = Get-Item -LiteralPath $Path
  if ($file.LastWriteTime -lt $Since) { throw "$Path is older than this run, so the build output is stale. Run again with -Clean." }
  if ($file.Length -lt $MinBytes) { throw "$Path is too small to be complete." }
}

function New-SignedManifest($Context, [string]$Kind, [string]$Platform, [string]$Asset) {
  $file = Join-Path $Context.Dist "$Kind-update.json"
  $null = Invoke-Manifest $Context @('train', '--kind', $Kind, '--version', $Context.Version, '--build', "$($Context.Build)", '--channel', 'stable',
    '--commit', $Context.Commit, '--repo', $script:AuraRepo, '--tag', "build-$($Context.Build)", '--asset', "$Platform=$Asset", '--output', $file)
  Protect-Manifest $Context $file
  return $file
}

# Signs a manifest, then checks it with the public key the apps carry.
function Protect-Manifest($Context, [string]$File) {
  $null = Invoke-Manifest $Context @('sign', '--manifest', $File) -WithKey
  $null = Invoke-Manifest $Context @('verify', '--manifest', $File, '--public-key', $Context.Settings.publicKey)
}

function Write-ReleaseNotes($Context) {
  $lines = @()
  if ($Context.Options.Notes) { $lines += $Context.Options.Notes }
  else {
    $last = @($Context.Releases | Where-Object { $_.Released }) | Select-Object -Last 1
    $lines += 'What changed:'
    $lines += Get-ChangeList $Context.Root "$(if ($last) { $last.Commit })"
  }
  $lines += @('', "Built from ``$($Context.Commit)``. Installed apps check each file's signature and SHA-256 before they install it.")
  foreach ($file in $Context.Installer, $Context.Apk) {
    if ($file) { $lines += "- ``$(Split-Path -Leaf $file)`` SHA-256: ``$((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLower())``" }
  }
  if ($Context.Apk) { $lines += "- Phone key SHA-256: ``$($Context.Settings.certificateSha256)``" }
  $path = Join-Path $Context.TempDir 'release-notes.md'
  [IO.File]::WriteAllText($path, ($lines -join "`n") + "`n")   # UTF-8 without a byte-order mark
  return $path
}

# The release holds every file before anyone can see it; the channel the apps read changes last.
function Publish-Release($Context, [string[]]$Manifests) {
  Write-Step "Publishing AURA $($Context.Version), build $($Context.Build)"
  $tag = "build-$($Context.Build)"
  $files = @($Context.Installer, $Context.Apk | Where-Object { $_ })
  foreach ($manifest in $Manifests) { $files += @($manifest, "$manifest.sig") }
  $notes = Write-ReleaseNotes $Context
  $created = Invoke-Gh (@('release', 'create', $tag) + $files + @('--repo', $script:AuraRepo, '--target', $Context.Commit, '--draft',
      '--title', "AURA $($Context.Version) build $($Context.Build)", '--notes-file', $notes))
  $shown = if ($created.Code -eq 0) { Invoke-Gh @('release', 'edit', $tag, '--repo', $script:AuraRepo, '--draft=false', '--latest') } else { $created }
  if ($shown.Code -ne 0) {
    # Only ever the draft this run made: a published release is never deleted.
    $draft = Invoke-Gh @('release', 'view', $tag, '--repo', $script:AuraRepo, '--json', 'isDraft', '--jq', '.isDraft')
    if ($draft.Code -eq 0 -and $draft.Text.Trim() -eq 'true') { $null = Invoke-Gh @('release', 'delete', $tag, '--repo', $script:AuraRepo, '--yes') }
    throw "GitHub did not take the release, so no app was told about it. Run again.`n  $($shown.Text)"
  }
  Update-StableChannel $Context $Manifests
}

function Update-StableChannel($Context, [string[]]$Manifests) {
  if ((Invoke-Gh @('release', 'view', 'channel-stable', '--repo', $script:AuraRepo)).Code -ne 0) {
    $made = Invoke-Gh @('release', 'create', 'channel-stable', '--repo', $script:AuraRepo, '--target', $Context.Commit, '--prerelease', '--latest=false',
      '--title', 'Update channel', '--notes', 'The signed files installed AURA apps read to find updates, and the newest installers. Do not delete this release.')
    if ($made.Code -ne 0) { throw "The update channel could not be created.`n  $($made.Text)" }
  }
  # Copies with fixed names, for first installs.
  $copies = @()
  foreach ($pair in @(@($Context.Installer, 'aura-desktop-setup.exe'), @($Context.Apk, 'aura-android.apk'))) {
    if ($pair[0]) { $copy = Join-Path $Context.TempDir $pair[1]; Copy-Item -LiteralPath $pair[0] -Destination $copy -Force; $copies += $copy }
  }
  $signed = @()
  foreach ($manifest in $Manifests) { $signed += @($manifest, "$manifest.sig") }
  foreach ($batch in @(, $copies) + @(, $signed)) {
    if (@($batch).Count -eq 0) { continue }
    $sent = Invoke-Gh (@('release', 'upload', 'channel-stable') + $batch + @('--repo', $script:AuraRepo, '--clobber'))
    if ($sent.Code -ne 0) { $sent = Invoke-Gh (@('release', 'upload', 'channel-stable') + $batch + @('--repo', $script:AuraRepo, '--clobber')) }
    if ($sent.Code -ne 0) { throw "The files are on GitHub, but the update channel was not changed completely. Run again: a new release repairs it.`n  $($sent.Text)" }
  }
  foreach ($manifest in $Manifests) { Assert-Published $Context $manifest }
}

# Reads the channel back the way an installed app does.
function Assert-Published($Context, [string]$Manifest, [int]$Tries = 6, [int]$WaitSeconds = 5) {
  $name = Split-Path -Leaf $Manifest
  $copy = Join-Path $Context.TempDir "live-$name"
  $url = "$($Context.FeedBase)/channel-stable/$name"
  for ($i = 1; $i -le $Tries; $i++) {
    if ((Save-Url $url $copy) -and (Save-Url "$url.sig" "$copy.sig") -and
      (Get-FileHash -LiteralPath $copy).Hash -eq (Get-FileHash -LiteralPath $Manifest).Hash) {
      $null = Invoke-Manifest $Context @('verify', '--manifest', $copy, '--public-key', $Context.Settings.publicKey)
      return
    }
    if ($i -lt $Tries) { Start-Sleep -Seconds $WaitSeconds }
  }
  throw "The release was uploaded, but reading $url back did not return it. Check your connection and the page https://github.com/$script:AuraRepo/releases"
}

function Get-NewestWebsiteRun {
  $listed = Invoke-Gh @('run', 'list', '--repo', $script:AuraRepo, '--workflow', 'desktop-main-channel.yml', '--limit', '1', '--json', 'databaseId', '--jq', '.[0].databaseId')
  if ($listed.Code -eq 0) { return $listed.Text.Trim() } else { return '' }
}

# The website's Windows installer comes from this release too. A problem here never undoes the release.
function Update-Website($Context) {
  Write-Step 'Refreshing the installer on the website'
  $before = Get-NewestWebsiteRun
  if ((Invoke-Gh @('workflow', 'run', 'desktop-main-channel.yml', '--repo', $script:AuraRepo, '--ref', 'main', '-f', "build=$($Context.Build)")).Code -ne 0) {
    Write-Caution 'The website refresh could not be started. The release itself is out.'
    return
  }
  $id = ''
  for ($i = 0; $i -lt 12 -and -not $id; $i++) {
    Start-Sleep -Seconds $Context.PollSeconds
    $newest = Get-NewestWebsiteRun
    if ($newest -and $newest -ne $before) { $id = $newest }
  }
  if (-not $id) { Write-Caution 'The website refresh was started, but its result is not visible yet. Look at Actions on GitHub.'; return }
  if ((Invoke-Gh @('run', 'watch', $id, '--repo', $script:AuraRepo, '--exit-status')).Code -eq 0) { Write-Host 'The website offers this build.'; return }
  Write-Caution "The website still offers an older installer. The release itself is out. Try the refresh again with: gh run rerun $id --failed --repo $script:AuraRepo"
  Write-Caution 'Do that soon: Railway skips restarts for changed settings while the newest commit has a failed run.'
}

# Desktop only: the earlier build's manifest again, marked as a deliberate step back.
function Invoke-Rollback($Context) {
  $build = $Context.Options.Rollback
  $release = @($Context.Releases | Where-Object { $_.Build -eq $build -and $_.Released }) | Select-Object -First 1
  if (-not $release) { throw "There is no published build $build." }
  Write-Step "Putting the desktop app back to build $build"
  $source = Join-Path $Context.TempDir 'rollback.json'
  $base = "$($Context.FeedBase)/build-$build/desktop-update.json"
  if (-not ((Save-Url $base $source) -and (Save-Url "$base.sig" "$source.sig"))) { throw "Build $build has no desktop app." }
  $null = Invoke-Manifest $Context @('verify', '--manifest', $source, '--public-key', $Context.Settings.publicKey)
  $file = Join-Path $Context.Dist 'desktop-update.json'
  $null = Invoke-Manifest $Context @('promote', '--from', $source, '--channel', 'stable', '--rollback', '--output', $file)
  Protect-Manifest $Context $file
  Update-StableChannel $Context @($file)
  $Context.Build = $build
  if (-not $Context.Options.NoWebsite) { Update-Website $Context }
  Write-Host "`nInstalled desktop apps go back to build $build. Phones cannot go back: publish a fixed release for them." -ForegroundColor Green
}

# pub get and the code generators rewrite a few tracked files; put exactly those back.
function Restore-GeneratedFiles($Context) {
  $changed = @((Invoke-Git $Context.Root @('diff', '--name-only')).Lines | Where-Object {
      $_ -match '^(aura_client|aura_hostd)/pubspec\.lock$|^aura_client/analysis_options\.yaml$|^aura_client/lib/l10n/generated/|^aura_client/(windows|linux|macos)/[Ff]lutter/[Gg]enerated' })
  if ($changed.Count -gt 0) { $null = Invoke-Git $Context.Root (@('checkout', '--') + $changed) }
}

function New-DeployContext([string]$Root, [hashtable]$Options) {
  $temp = Join-Path ([IO.Path]::GetPathRoot($Root)) 'aura-deploy-tmp'
  return @{
    Root = $Root; Options = $Options; TempDir = $temp; Dist = ''; Log = ''; Started = Get-Date; PollSeconds = 5
    Phone = $Options.Only -ne 'desktop'; Desktop = $Options.Only -ne 'phone'
    Settings = $null; FlutterDir = $Options.FlutterDir; Tools = $null; ManifestPython = ''; Releases = @()
    Commit = ''; Build = 0; Version = ''; AppBaseUrl = ''; Installer = ''; Apk = ''
    FeedBase = "https://github.com/$script:AuraRepo/releases/download"
  }
}

function Invoke-AuraDeploy([string]$Root, [hashtable]$Options) {
  if ($Options.Version -and $Options.Version -notmatch $script:AuraVersionPattern) { throw "-Version must look like 3.1.0, not '$($Options.Version)'." }
  $context = New-DeployContext $Root $Options
  $savedTemp = $env:TEMP; $savedTmp = $env:TMP; $savedJava = $env:JAVA_HOME
  $building = $false
  try {
    Write-Step 'Checking this PC'
    $context.Settings = Get-ReleaseSettings
    if (-not $context.FlutterDir -and $context.Settings) { $context.FlutterDir = "$($context.Settings.flutterDir)" }
    $context.Tools = Find-Tools $context
    if ($Options.Setup) {
      if (-not $context.Tools.Python) { throw 'Python 3.11 or later is missing. Install it: winget install Python.Python.3.12' }
      if (-not $context.Tools.Keytool) { throw 'keytool is missing. It comes with Android Studio (or any JDK 17).' }
      New-ReleaseKeys $context
      return
    }
    $problems = @(Get-Problems $context)
    if ($problems.Count -gt 0) {
      Write-Host "`nThis PC is not ready yet:" -ForegroundColor Yellow
      foreach ($problem in $problems) { Write-Host "  - $problem" }
      throw "$($problems.Count) thing(s) to fix. Nothing was built or published."
    }
    Write-Host 'Everything needed is here.'
    if ($Options.PreflightOnly) { return }

    if ($Options.FlutterDir -and "$($context.Settings.flutterDir)" -ne $Options.FlutterDir) {
      $context.Settings | Add-Member -NotePropertyName flutterDir -NotePropertyValue $Options.FlutterDir -Force
      Save-ReleaseSettings $context.Settings
    }
    # A full C: drive is the usual cause of "Could not write file", so temporary files go beside the project.
    $context.Dist = Join-Path $context.TempDir 'dist'
    Remove-Folder $context.Dist
    New-Item -ItemType Directory -Force -Path $context.Dist | Out-Null
    $context.Log = Join-Path $context.TempDir ('deploy-' + $context.Started.ToString('yyyyMMdd-HHmmss') + '.log')
    $env:TEMP = $context.TempDir; $env:TMP = $context.TempDir
    if ($context.Tools.JavaHome) { $env:JAVA_HOME = $context.Tools.JavaHome }

    if ($Options.Rollback -gt 0) {
      $context.Commit = (Invoke-Git $Root @('rev-parse', 'HEAD')).Text.Trim()
      $context.ManifestPython = Get-ManifestPython $Root $context.Tools.Python
      $context.Releases = @(Get-AuraReleases)
      Invoke-Rollback $context
      return
    }

    Update-FromMain $context
    if ($Options.Restart) { return }
    $context.ManifestPython = Get-ManifestPython $Root $context.Tools.Python
    Assert-ServerIsReady $context

    $context.Releases = @(Get-AuraReleases)
    Assert-SameKeysAsLastRelease $context
    $last = @($context.Releases | Where-Object { $_.Released -and $_.Version }) | Select-Object -Last 1
    $lastVersion = if ($last) { $last.Version } else { '' }
    $context.Build = Get-NextBuildNumber @($context.Releases | ForEach-Object { $_.Tag })
    $context.Version = if ($Options.Version) { $Options.Version } else { Get-NextVersion (Read-PubspecVersion (Join-Path $Root 'aura_client\pubspec.yaml')) $lastVersion }
    if ($lastVersion -and (Compare-AuraVersion $context.Version $lastVersion) -lt 0) { throw "-Version $($context.Version) is lower than the last release, $lastVersion." }
    $context.AppBaseUrl = Get-AppBaseUrl $context
    Write-Host "This release is AURA $($context.Version), build $($context.Build)" -ForegroundColor Green

    $building = $true
    if ($context.Phone) { Set-SigningEnvironment $context }
    $client = Join-Path $Root 'aura_client'
    Write-Step 'Preparing the code'
    if ($Options.Clean) { $null = Invoke-Checked 'flutter clean' $context.Tools.Flutter @('clean') -WorkDir $client -Log $context.Log }
    $null = Invoke-Checked 'Getting the app''s packages' $context.Tools.Flutter @('pub', 'get') -WorkDir $client -Log $context.Log
    $dart = Join-Path (Split-Path -Parent $context.Tools.Flutter) 'dart.bat'
    $null = Invoke-Checked 'Generating the database code' $dart @('run', 'build_runner', 'build', '--delete-conflicting-outputs') -WorkDir $client -Log $context.Log

    if ($context.Phone) { Build-Phone $context }
    if ($context.Desktop) { Build-Desktop $context }

    Write-Step 'Signing the update'
    $manifests = @()
    if ($context.Desktop) { $manifests += New-SignedManifest $context 'desktop' 'windows-x64' $context.Installer }
    if ($context.Phone) { $manifests += New-SignedManifest $context 'android' 'android' $context.Apk }
    if ($Options.NoRelease) {
      Write-Host "`nBuilt and checked, not published (-NoRelease). The files are in $($context.Dist)" -ForegroundColor Green
      return
    }
    Publish-Release $context $manifests
    if ($context.Desktop -and -not $Options.NoWebsite) { Update-Website $context }
    Write-Host ("`nPublished AURA {0}, build {1}. Installed apps pick it up within 4 hours, or at their next start." -f $context.Version, $context.Build) -ForegroundColor Green
    Write-Host "First install: https://github.com/$script:AuraRepo/releases/tag/channel-stable"
  } finally {
    if ($building) {
      Stop-Gradle $context   # its background process keeps the signing environment
      Restore-GeneratedFiles $context
    }
    Clear-SigningEnvironment
    $env:TEMP = $savedTemp; $env:TMP = $savedTmp; $env:JAVA_HOME = $savedJava
  }
}
