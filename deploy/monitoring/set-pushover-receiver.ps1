<#
Loads a Pushover receiver into the Grafana Cloud stack's hosted Alertmanager, so AURA's data
source-managed alerts reach a phone.
Runbook: docs/deployment/observability.md, section 2. -BaseUrl and -InstanceId are the stack's
amInstanceUrl and amInstanceId.

It asks for three secrets at hidden prompts. They are kept in memory, sent only to the
Alertmanager, and never printed. An existing configuration is saved first and is replaced only
when you type REPLACE.

Critical alerts are sent as Pushover emergencies (repeat each minute until acknowledged),
warnings as normal messages, info quietly.
#>
param(
    [Parameter(Mandatory = $true)][string]$BaseUrl,
    [Parameter(Mandatory = $true)][string]$InstanceId,
    [string]$BackupDir = $env:USERPROFILE
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$secrets = @()

function Hide-Secrets([string]$Text) {
    foreach ($secret in $script:secrets) { if ($secret) { $Text = $Text.Replace($secret, '***') } }
    $Text
}

function Stop-With([string]$Message) {
    Write-Host (Hide-Secrets $Message)
    exit 1
}

function Read-Secret([string]$Prompt, [string]$Pattern, [string]$Expected) {
    $secure = Read-Host $Prompt -AsSecureString
    $value = (New-Object System.Net.NetworkCredential('', $secure)).Password.Trim()
    if ($value -cnotmatch $Pattern) {
        Stop-With "That does not look right: expected $Expected. If Ctrl+V did not paste, try a right-click. Nothing was sent."
    }
    $script:secrets += $value
    $value
}

function Invoke-Alertmanager([string]$Method, [string]$Body) {
    $request = @{
        Uri = "$BaseUrl/api/v1/alerts"; Method = $Method; UseBasicParsing = $true; TimeoutSec = 30
        Headers = @{ Authorization = "Basic $script:basic" }
    }
    if ($Body) {
        $request.Body = [Text.Encoding]::UTF8.GetBytes($Body)
        $request.ContentType = 'application/yaml'
    }
    try {
        $response = Invoke-WebRequest @request
        $content = $response.Content
        if ($content -is [byte[]]) { $content = [Text.Encoding]::UTF8.GetString($content) }
        return @{ Status = [int]$response.StatusCode; Content = [string]$content }
    }
    catch {
        $failed = $_.Exception.Response
        if (-not $failed) { Stop-With "Could not reach $BaseUrl ($($_.Exception.Message))" }
        return @{ Status = [int]$failed.StatusCode; Content = [string]$_.ErrorDetails.Message }
    }
}

$target = [Uri]$BaseUrl
if ($target.Scheme -ne 'https' -and -not $target.IsLoopback) { Stop-With 'The address must use https.' }

$cloudToken = Read-Secret 'Grafana access policy token (alerts:read and alerts:write)' '^glc_[A-Za-z0-9+/=_-]+$' 'a token starting with glc_'
$userKey = Read-Secret 'Pushover user key' '^[A-Za-z0-9]{30}$' '30 letters and digits'
$appToken = Read-Secret 'Pushover application token' '^[A-Za-z0-9]{30}$' '30 letters and digits'

$BaseUrl = $BaseUrl.TrimEnd('/')
$basic = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("${InstanceId}:$cloudToken"))
$secrets += $basic

$current = Invoke-Alertmanager 'GET'
if ($current.Status -eq 200) {
    $backup = Join-Path $BackupDir ('aura-alertmanager-backup-{0}.yaml' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
    [IO.File]::WriteAllText($backup, $current.Content)
    $names = [regex]::Matches($current.Content, '(?m)^\s*-?\s*name:\s*(\S+)') |
        ForEach-Object { $_.Groups[1].Value.Trim('"', "'") } | Select-Object -Unique
    Write-Host "A configuration already exists. A copy is saved at: $backup"
    Write-Host "Receivers in it: $($names -join ', ')"
    Write-Host '(That file may hold secrets. Do not paste it anywhere.)'
    if ((Read-Host 'Type REPLACE to overwrite it, anything else to stop') -cne 'REPLACE') { Stop-With 'Nothing was changed.' }
}
elseif ($current.Status -ne 404) {
    Stop-With "Reading the current configuration failed: HTTP $($current.Status) $($current.Content). Nothing was changed."
}

$config = @'
alertmanager_config: |
  route:
    receiver: pushover-warning
    group_by: [alertname, dependency]
    group_wait: 30s
    group_interval: 5m
    repeat_interval: 4h
    routes:
      - matchers: ['severity="critical"']
        receiver: pushover-critical
      - matchers: ['severity="info"']
        receiver: pushover-info
  receivers:
    - name: pushover-critical
      pushover_configs:
        - user_key: "__USER__"
          token: "__APP__"
          priority: '{{ if eq .Status "firing" }}2{{ else }}0{{ end }}'
          retry: 1m
          expire: 1h
          send_resolved: true
    - name: pushover-warning
      pushover_configs:
        - user_key: "__USER__"
          token: "__APP__"
          priority: '0'
          send_resolved: true
    - name: pushover-info
      pushover_configs:
        - user_key: "__USER__"
          token: "__APP__"
          priority: '-1'
          send_resolved: false
'@
$config = $config.Replace('__USER__', $userKey).Replace('__APP__', $appToken)

$loaded = Invoke-Alertmanager 'POST' $config
if ($loaded.Status -ne 201) {
    Stop-With "The Alertmanager refused the configuration: HTTP $($loaded.Status) $($loaded.Content)"
}

$check = Invoke-Alertmanager 'GET'
if ($check.Status -ne 200 -or $check.Content -notmatch 'pushover-critical') {
    Stop-With "Uploaded, but reading it back failed (HTTP $($check.Status)). Check before relying on it."
}
Write-Host 'Loaded. Alerts already firing should reach your phone within a few minutes.'
Write-Host 'Critical ones repeat every minute until you acknowledge them in Pushover.'
exit 0
