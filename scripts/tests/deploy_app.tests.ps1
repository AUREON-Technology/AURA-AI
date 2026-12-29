# Runs scripts/deploy_app_lib.ps1 against a throwaway repository, real git, a real keystore and real
# Ed25519 signatures. Only the slow or outside parts are stand-ins: the Flutter, Dart, installer and
# apksigner programs, GitHub (a folder) and the live server.
#
#   pwsh scripts/tests/deploy_app.tests.ps1        (or Windows PowerShell: powershell -File ...)
#
# Needs git, keytool (any JDK) and a Python with deploy/ci/desktop-signing.lock installed
# (AURA_TEST_PYTHON names it; default: python). Exits 1 when a check fails.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
. (Join-Path $repo 'scripts/deploy_app_lib.ps1')

$sandbox = Join-Path ([IO.Path]::GetTempPath()) ('aura-deploy-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $sandbox | Out-Null
$onWindows = $env:OS -eq 'Windows_NT'
$testPython = if ($env:AURA_TEST_PYTHON) { $env:AURA_TEST_PYTHON } else { 'python' }
$savedProfile = $env:USERPROFILE
$env:USERPROFILE = Join-Path $sandbox 'profile'
New-Item -ItemType Directory -Force -Path $env:USERPROFILE | Out-Null
$fakeCert = 'AB' * 32

$script:failed = 0; $script:passed = 0
function Check([string]$Name, [bool]$Ok) {
  if ($Ok) { $script:passed++; Write-Host "  ok    $Name" } else { $script:failed++; Write-Host "  FAIL  $Name" -ForegroundColor Red }
}
function CheckThrows([string]$Name, [string]$Pattern, [scriptblock]$Body) {
  try { $null = & $Body; Check "$Name (nothing was thrown)" $false }
  catch { Check "$Name" ("$($_.Exception.Message)" -match $Pattern); if ("$($_.Exception.Message)" -notmatch $Pattern) { Write-Host "        got: $($_.Exception.Message)" } }
}

# ------------------------------------------------------------------ stand-ins
Set-Item -Path Function:Invoke-RealTool -Value (Get-Item -Path Function:Invoke-Tool).ScriptBlock
$script:State = @{}
function Reset-State {
  $script:State = @{ Calls = @(); FailPhone = 0; FailDesktop = $false; Cert = ''; FailPublish = $false; WebsiteOk = $true; Live = ''; RunId = 10; TransientOnce = $false; Push = 'true' }
}
$github = Join-Path $sandbox 'github'
New-Item -ItemType Directory -Force -Path $github | Out-Null
function Answer([int]$Code, [string]$Text = '') { [pscustomobject]@{ Code = $Code; Text = $Text; Lines = @($Text -split "`n") } }
function Write-Big([string]$Path, [string]$Text) {
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Path) | Out-Null
  [IO.File]::WriteAllText($Path, $Text + ('x' * 6MB))
}
function Get-Option([string[]]$Arguments, [string]$Name) { $i = [array]::IndexOf($Arguments, $Name); if ($i -ge 0) { return $Arguments[$i + 1] } else { return '' } }

function Invoke-FakeGh([string[]]$A) {
  $line = $A -join ' '
  if ($line -like 'auth status*') { return (Answer 0) }
  if ($line -match '^api repos/\S+ --jq \.permissions') { return (Answer 0 $script:State.Push) }
  if ($line -match 'actions/variables') { return (Answer 0 'https://web.example/app') }
  if ($line -match '^api .*releases\?per_page') {
    $all = @(Get-ChildItem -LiteralPath $github -Directory | ForEach-Object { Get-Content -LiteralPath (Join-Path $_.FullName '.meta.json') -Raw })
    return (Answer 0 ('[' + ($all -join ',') + ']'))
  }
  if ($line -like 'workflow run*') { $script:State.RunId++; return (Answer 0) }
  if ($line -like 'run list*') { return (Answer 0 "$($script:State.RunId)") }
  if ($line -like 'run watch*') { return (Answer $(if ($script:State.WebsiteOk) { 0 } else { 1 })) }
  $folder = Join-Path $github $A[2]
  $meta = Join-Path $folder '.meta.json'
  switch ($A[1]) {
    'view' {
      if (-not (Test-Path -LiteralPath $meta)) { return (Answer 1 'release not found') }
      return (Answer 0 "$((Get-Content -LiteralPath $meta -Raw | ConvertFrom-Json).draft)".ToLower())
    }
    'create' {
      New-Item -ItemType Directory -Force -Path $folder | Out-Null
      $notes = Get-Option $A '--notes-file'
      $body = if ($notes) { [IO.File]::ReadAllText($notes) } else { Get-Option $A '--notes' }
      @{ tag_name = $A[2]; name = (Get-Option $A '--title'); draft = ($A -contains '--draft'); prerelease = ($A -contains '--prerelease'); target_commitish = (Get-Option $A '--target'); body = $body } | ConvertTo-Json | Set-Content -LiteralPath $meta
      foreach ($file in $A[3..($A.Count - 1)]) { if ($file -like '--*') { break }; Copy-Item -LiteralPath $file -Destination $folder }
      return (Answer 0)
    }
    'edit' {
      if ($script:State.FailPublish) { return (Answer 1 'HTTP 502') }
      $value = Get-Content -LiteralPath $meta -Raw | ConvertFrom-Json; $value.draft = $false
      $value | ConvertTo-Json | Set-Content -LiteralPath $meta
      return (Answer 0)
    }
    'upload' { foreach ($file in $A[3..($A.Count - 1)]) { if ($file -like '--*') { break }; Copy-Item -LiteralPath $file -Destination $folder -Force }; return (Answer 0) }
    'delete' { Remove-Item -LiteralPath $folder -Recurse -Force; return (Answer 0) }
  }
  throw "The test's GitHub does not know: $line"
}

function Invoke-Tool {
  param([string]$Exe, [string[]]$Arguments = @(), [string]$WorkDir = '', [string]$Log = '', [switch]$Show)
  $name = (($Exe -split '[\\/]')[-1]) -replace '\.(exe|bat)$', ''
  $script:State.Calls += "$name $($Arguments -join ' ')"
  switch ($name) {
    'gh' { return (Invoke-FakeGh $Arguments) }
    'cmd' { return (Answer 0) }
    'flutter' {
      if ($Arguments[0] -ne 'build') {
        if ($Arguments[0] -eq 'pub') { Add-Content -LiteralPath (Join-Path $WorkDir 'pubspec.lock') -Value 'rewritten by pub get' }
        return (Answer 0)
      }
      if ($Arguments[1] -eq 'apk') {
        if ($script:State.TransientOnce) { $script:State.TransientOnce = $false; return (Answer 1 'PathExistsException: errno = 183') }
        if ($script:State.FailPhone) { return (Answer 1 'compile error') }
        Write-Big (Join-Path $WorkDir 'build/app/outputs/flutter-apk/app-release.apk') "apk $($Arguments -join ' ')"
      } else {
        if ($script:State.FailDesktop) { return (Answer 1 'link error') }
        Write-Big (Join-Path $WorkDir 'build/windows/x64/runner/Release/aura_client.exe') 'exe'
      }
      return (Answer 0)
    }
    'dart' { if ($Arguments[0] -eq 'compile') { Write-Big (Join-Path $WorkDir 'build/aura_hostd.exe') 'daemon' }; return (Answer 0) }
    'aura_hostd' { return (Answer 64) }
    'ISCC' {
      $out = (@($Arguments | Where-Object { $_ -like '/DOutputDir=*' })[0]).Substring(12); $file = (@($Arguments | Where-Object { $_ -like '/Faura*' })[0]).Substring(2)
      Write-Big (Join-Path $out "$file.exe") 'installer'; return (Answer 0)
    }
    'apksigner' { return (Answer 0 "Signer #1 certificate SHA-256 digest: $($script:State.Cert.ToLower())") }
  }
  return (Invoke-RealTool -Exe $Exe -Arguments $Arguments -WorkDir $WorkDir -Log $Log -Show:$Show)
}
function Get-UrlText([string]$Url) { if ($script:State.Live) { return "{`"git_sha`": `"$($script:State.Live)`"}" } else { return $null } }
function Save-Url([string]$Url, [string]$Path) {
  $file = Join-Path $github ($Url -replace '^.*/releases/download/', '')
  if (-not (Test-Path -LiteralPath $file)) { return $false }
  Copy-Item -LiteralPath $file -Destination $Path -Force; return $true
}
$realKeytool = (Get-Command keytool -CommandType Application | Select-Object -First 1).Source
$script:Missing = @()
function Find-Tools($Context) {
  $tools = [pscustomobject]@{ Git = 'git'; Gh = 'gh'; Curl = 'curl'; Python = $testPython; Flutter = 'flutter-sdk/bin/flutter.bat'; JavaHome = ''; Keytool = $realKeytool
    AndroidSdk = 'sdk'; Apksigner = 'apksigner.bat'; VisualStudio = 'vs'; InnoSetup = 'ISCC.exe' }
  foreach ($name in $script:Missing) { $tools.$name = '' }
  return $tools
}
$script:FakeFlutter = '3.44.6'
function Get-FlutterVersion([string]$Flutter) { return $script:FakeFlutter }
function Test-OtherFlutterBuild { return $false }
function Get-ManifestPython([string]$Root, [string]$Python) { return $testPython }
if (-not $onWindows) { function Protect-ReleaseHome([string]$Path) { } }
function Read-Host { param([string]$Prompt, [switch]$AsSecureString) return (ConvertTo-SecureString 'correct horse' -AsPlainText -Force) }
$realNewContext = (Get-Item -Path Function:New-DeployContext).ScriptBlock
function New-DeployContext([string]$Root, [hashtable]$Options) {
  $context = & $realNewContext $Root $Options
  $context.TempDir = Join-Path $sandbox 'tmp'; $context.PollSeconds = 0
  return $context
}

# ------------------------------------------------------------------ a small AURA
$origin = Join-Path $sandbox 'AUREON-Technology/AURA-AI.git'
$work = Join-Path $sandbox 'AURA AI'
function RepoGit([string[]]$Arguments, [string]$At = $work) {
  $result = Invoke-RealTool -Exe 'git' -Arguments (@('-C', $At) + $Arguments)
  if ($result.Code -ne 0) { throw "git $Arguments : $($result.Text)" }
  return $result.Text.Trim()
}
function Add-Commit([string]$File, [string]$Text, [string]$Message, [string]$At = $work) {
  $path = Join-Path $At $File
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $path) | Out-Null
  [IO.File]::AppendAllText($path, "$Text`n")
  $null = RepoGit @('add', '-A') $At; $null = RepoGit @('commit', '-q', '-m', $Message) $At
}
New-Item -ItemType Directory -Force -Path $origin, $work | Out-Null
$null = RepoGit @('init', '-q', '--bare', '-b', 'main') $origin
$null = RepoGit @('init', '-q', '-b', 'main')
$null = RepoGit @('config', 'user.email', 'test@example.com'); $null = RepoGit @('config', 'user.name', 'Test'); $null = RepoGit @('config', 'core.autocrlf', 'false')
foreach ($file in 'scripts/desktop_update_manifest.py', 'scripts/deploy_app.ps1', 'scripts/deploy_app_lib.ps1', 'deploy_app.ps1') {
  $target = Join-Path $work $file
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
  Copy-Item -LiteralPath (Join-Path $repo $file) -Destination $target
}
[IO.File]::WriteAllText((Join-Path $work '.gitignore'), "build/`n__pycache__/`n")
Add-Commit 'aura_client/pubspec.yaml' 'version: 3.0.1' 'Client'
Add-Commit 'aura_client/pubspec.lock' 'lock' 'Lock'
Add-Commit 'aura_hostd/pubspec.yaml' 'name: aura_hostd' 'Daemon'
Add-Commit 'aura_backend/app.py' 'one' 'Server'
$null = RepoGit @('remote', 'add', 'origin', ($origin -replace '\\', '/')); $null = RepoGit @('push', '-q', '-u', 'origin', 'main')
$other = Join-Path $sandbox 'other'
$null = RepoGit @('clone', '-q', $origin, $other) $sandbox
$null = RepoGit @('config', 'user.email', 'test@example.com') $other; $null = RepoGit @('config', 'user.name', 'Test') $other

function New-Options([hashtable]$Changed = @{}) {
  $options = @{ Setup = $false; Keystore = ''; KeyAlias = 'aura-upload'; PreflightOnly = $false; Only = 'both'; Version = ''; Notes = ''; NoRelease = $false; NoWebsite = $false
    Rollback = 0; Clean = $false; SkipServerCheck = $false; AnyFlutter = $false; FlutterDir = ''; AppBaseUrl = ''; BackendUrl = 'https://api.example'; MinFreeGb = 0; Restart = $false }
  foreach ($key in $Changed.Keys) { $options[$key] = $Changed[$key] }
  return $options
}
function Deploy([hashtable]$Changed = @{}) { Invoke-AuraDeploy -Root $work -Options (New-Options $Changed) }
function Get-Builds { return @(Get-ChildItem -LiteralPath $github -Directory | Where-Object { $_.Name -like 'build-*' } | ForEach-Object { $_.Name } | Sort-Object) }
function Get-Channel([string]$Kind) { return (Get-Content -LiteralPath (Join-Path $github "channel-stable/$Kind-update.json") -Raw | ConvertFrom-Json) }
function Use-Good { Reset-State; $script:State.Cert = (Get-ReleaseSettings).certificateSha256.Replace(':', ''); $script:State.Live = RepoGit @('rev-parse', 'HEAD') }

try {
  Reset-State
  Write-Host 'Numbers'
  Check 'the first build is 2000' ((Get-NextBuildNumber @()) -eq 2000)
  Check 'an older counter does not lower it' ((Get-NextBuildNumber @('build-1042', 'channel-stable')) -eq 2000)
  Check 'the next build is one above the highest, in any order' ((Get-NextBuildNumber @('build-2009', 'build-2010', 'build-999')) -eq 2011)
  Check 'the first version is one patch above pubspec' ((Get-NextVersion '3.0.1' '') -eq '3.0.2')
  Check 'then one patch above the last release' ((Get-NextVersion '3.0.1' '3.0.9') -eq '3.0.10')
  Check 'a raised pubspec version is used as it is' ((Get-NextVersion '3.1.0' '3.0.10') -eq '3.1.0')

  Write-Host 'Before the keys exist'
  $script:Missing = @('InnoSetup', 'VisualStudio')
  CheckThrows 'a missing tool stops the check' '3 thing' { Deploy @{ PreflightOnly = $true } }
  $script:Missing = @()
  $script:FakeFlutter = '3.50.3'
  CheckThrows 'an untested Flutter stops the check' '2 thing' { Deploy @{ PreflightOnly = $true } }
  $script:FakeFlutter = '3.44.6'
  $script:State.Push = 'false'
  CheckThrows 'an account that cannot publish stops the check' '2 thing' { Deploy @{ PreflightOnly = $true } }

  Write-Host 'Setup'
  Reset-State
  Deploy @{ Setup = $true }
  $settings = Get-ReleaseSettings
  Check 'the phone key has both fingerprints' ($settings.certificateSha1.Length -eq 59 -and $settings.certificateSha256.Length -eq 95)
  Check 'the update key has a public half' ($settings.publicKey -match '=$')
  $seed = (Get-Content -LiteralPath (Join-Path (Get-ReleaseHome) 'update-signing-key.txt') -Raw).Trim()
  $spoken = $script:State.Calls -join "`n"
  Check 'no secret is ever on a command line' (-not $spoken.Contains('correct horse') -and -not $spoken.Contains($seed))
  CheckThrows 'a second setup changes nothing' 'already exist' { Deploy @{ Setup = $true } }
  Check 'the PC is ready now' ($null -eq (Deploy @{ PreflightOnly = $true }))

  Write-Host 'The first release'
  $null = RepoGit @('pull', '-q') $other
  Add-Commit 'aura_client/lib/a.dart' 'a' 'Add a thing (from another PC)' $other; $null = RepoGit @('push', '-q') $other
  Use-Good
  Deploy
  Check 'origin main was pulled' (Test-Path -LiteralPath (Join-Path $work 'aura_client/lib/a.dart'))
  Check 'one release was published' ("$(Get-Builds)" -eq 'build-2000')
  $meta = Get-Content -LiteralPath (Join-Path $github 'build-2000/.meta.json') -Raw | ConvertFrom-Json
  Check 'it is not a draft, and is named AURA 3.0.2 build 2000' (-not $meta.draft -and $meta.name -eq 'AURA 3.0.2 build 2000')
  Check 'it was built from what is on GitHub' ($meta.target_commitish -eq (RepoGit @('rev-parse', 'origin/main')))
  Check 'the notes list what changed' ($meta.body -match 'Add a thing \(from another PC\)')
  Check 'it holds both apps' ((Test-Path -LiteralPath (Join-Path $github 'build-2000/aura-android-b2000.apk')) -and (Test-Path -LiteralPath (Join-Path $github 'build-2000/aura-desktop-windows-x64-b2000-setup.exe')))
  foreach ($kind in 'desktop', 'android') {
    $channel = Get-Channel $kind
    Check "the $kind channel points at build 2000 on stable" ($channel.build -eq 2000 -and $channel.channel -eq 'stable' -and $channel.version -eq '3.0.2')
    $platform = if ($kind -eq 'desktop') { $channel.platforms.'windows-x64' } else { $channel.platforms.android }
    $asset = Join-Path $github ($platform.url -replace '^.*/releases/download/', '')
    Check "the $kind checksum is the published file's" ((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -eq $platform.sha256)
  }
  Check 'first installs have fixed names' ((Test-Path -LiteralPath (Join-Path $github 'channel-stable/aura-android.apk')) -and (Test-Path -LiteralPath (Join-Path $github 'channel-stable/aura-desktop-setup.exe')))
  $calls = $script:State.Calls -join "`n"
  Check 'both apps carry the build number, feed and public key' (([regex]::Matches($calls, 'flutter build .*--build-number=2000 .*AURA_UPDATE_FEED_BASE=https://github.com/AUREON-Technology/AURA-AI/releases/download .*AURA_UPDATE_PUBLIC_KEY=')).Count -eq 2)
  Check 'the phone app is never split per processor' (-not $calls.Contains('split-per-abi'))
  Check 'the website was refreshed with this build' ($calls -match 'workflow run desktop-main-channel.yml .*build=2000')
  Check 'the channel changed only after the release was visible' ($calls.IndexOf('release edit build-2000') -lt $calls.IndexOf('release upload channel-stable'))
  Check 'the project folder is as it was' ((RepoGit @('status', '--porcelain')) -eq '')
  Check 'no secret is left in the environment' (-not $env:AURA_RELEASE_STORE_PASSWORD -and -not $env:DESKTOP_UPDATE_SIGNING_KEY)

  Write-Host 'The next release'
  Use-Good; $script:State.TransientOnce = $true; $script:State.WebsiteOk = $false
  Deploy
  Check 'the number and version go up, after one retry of a locked file' ("$(Get-Builds)" -eq 'build-2000 build-2001' -and (Get-Channel 'android').version -eq '3.0.3')
  Use-Good
  Deploy @{ Only = 'phone' }
  Check 'phone only: the desktop channel stays' ((Get-Channel 'android').build -eq 2002 -and (Get-Channel 'desktop').build -eq 2001)
  Use-Good
  Deploy @{ NoRelease = $true }
  Check '-NoRelease publishes nothing' ((Get-Builds).Count -eq 3)

  $null = Invoke-FakeGh @('release', 'create', 'build-2050', '--title', 'AURA 3.0.1 build 2050', '--prerelease', '--target', 'x')
  Use-Good
  Deploy @{ Only = 'phone' }
  Check 'a trial build only counts for the number, not for the version' ((Get-Channel 'android').build -eq 2051 -and (Get-Channel 'android').version -eq '3.0.5')

  Write-Host 'Stops before anyone gets anything'
  $count = (Get-Builds).Count
  Use-Good; $script:State.FailDesktop = $true
  CheckThrows 'a desktop app that does not build' 'desktop app did not build' { Deploy }
  Use-Good; $script:State.FailPhone = $true
  CheckThrows 'a phone app that does not build' 'phone app did not build' { Deploy }
  Use-Good; $script:State.Cert = $fakeCert
  CheckThrows 'a phone app signed with another key' 'another key' { Deploy }
  Use-Good; $script:State.Live = RepoGit @('rev-parse', 'HEAD~1')
  Deploy @{ NoRelease = $true }
  Check 'a server behind only on app code is fine' $true
  $null = RepoGit @('pull', '-q') $other
  Add-Commit 'aura_backend/app.py' 'two' 'Server change' $other; $null = RepoGit @('push', '-q') $other
  Use-Good
  CheckThrows 'a server that lacks main''s server code' 'newest server code' { Deploy }
  Use-Good; $script:State.Live = ''
  CheckThrows 'a server that does not answer' 'did not say' { Deploy }
  Use-Good
  [IO.File]::AppendAllText((Join-Path $work 'aura_client/pubspec.yaml'), "# mine`n")
  CheckThrows 'changes that are not committed' 'not committed' { Deploy }
  Check 'and they are left alone' ((RepoGit @('diff', '--name-only')) -eq 'aura_client/pubspec.yaml')
  $null = RepoGit @('checkout', '--', 'aura_client/pubspec.yaml')
  $null = RepoGit @('checkout', '-q', '-b', 'side')
  CheckThrows 'another branch' 'git checkout main' { Deploy }
  $null = RepoGit @('checkout', '-q', 'main')
  Add-Commit 'local.txt' 'x' 'Only here'
  CheckThrows 'commits GitHub does not have' 'does not have' { Deploy }
  $null = RepoGit @('reset', '-q', '--hard', 'origin/main')
  Use-Good; $script:State.FailPublish = $true
  CheckThrows 'a release GitHub does not take' 'did not take' { Deploy }
  Check 'its draft was removed' ((Get-Builds).Count -eq $count)
  Use-Good
  CheckThrows 'a version below the last one' 'lower than' { Deploy @{ Version = '3.0.1' } }

  $folder = Get-ReleaseHome
  $keyPath = Join-Path $folder 'update-signing-key.txt'; $settingsPath = Join-Path $folder 'settings.json'
  $goodSettings = Get-Content -LiteralPath $settingsPath -Raw
  $changed = $goodSettings | ConvertFrom-Json
  $env:DESKTOP_UPDATE_SIGNING_KEY = [Convert]::ToBase64String([byte[]](1..32))
  $changed.publicKey = (Invoke-RealTool -Exe $testPython -Arguments @((Join-Path $repo 'scripts/desktop_update_manifest.py'), 'public-key')).Text.Trim()
  Set-Content -LiteralPath $keyPath -Value $env:DESKTOP_UPDATE_SIGNING_KEY; Remove-Item Env:DESKTOP_UPDATE_SIGNING_KEY
  Save-ReleaseSettings $changed
  Use-Good
  CheckThrows 'another update key' 'not the one that signed the last release' { Deploy }
  Set-Content -LiteralPath $keyPath -Value $seed; Set-Content -LiteralPath $settingsPath -Value $goodSettings
  $changed = $goodSettings | ConvertFrom-Json; $changed.certificateSha256 = (@('CD') * 32) -join ':'
  Save-ReleaseSettings $changed
  Use-Good
  CheckThrows 'another phone key' 'Phones would refuse' { Deploy }
  $changed = $goodSettings | ConvertFrom-Json; $changed.password = 'not for this account'; $changed.keystore = 'Z:\old\pc\aura-upload.jks'
  Save-ReleaseSettings $changed
  Use-Good
  Deploy @{ NoRelease = $true }
  Check 'a restored backup asks for the password once and works' ((Get-ReleaseSettings).password -ne 'not for this account')
  Set-Content -LiteralPath $settingsPath -Value $goodSettings
  Check 'nothing was published by any of these' ((Get-Builds).Count -eq $count)

  Write-Host 'A newer script on main, and going back'
  $null = RepoGit @('pull', '-q') $other
  Add-Commit 'scripts/deploy_app_lib.ps1' '# newer' 'Newer script' $other; $null = RepoGit @('push', '-q') $other
  Use-Good
  $options = New-Options
  Invoke-AuraDeploy -Root $work -Options $options
  Check 'a newer script is started again, not mixed with the old one' ($options.Restart -and (Get-Builds).Count -eq $count)
  Use-Good
  Deploy @{ Rollback = 2000 }
  $channel = Get-Channel 'desktop'
  Check 'rollback marks the older desktop build and leaves phones alone' ($channel.build -eq 2000 -and $channel.rollback -and (Get-Channel 'android').build -eq 2051)
  Use-Good
  CheckThrows 'rollback to a build that does not exist' 'no published build' { Deploy @{ Rollback = 1234 } }
  Use-Good
  Deploy
  Check 'the release after a rollback is above every build' ((Get-Channel 'desktop').build -eq 2052 -and -not (Get-Channel 'desktop').rollback)
} finally {
  $env:USERPROFILE = $savedProfile
  Remove-Item -LiteralPath $sandbox -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "`n$script:passed passed, $script:failed failed"
if ($script:failed) { exit 1 }
exit 0
