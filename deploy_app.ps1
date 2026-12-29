# Wrapper: the script lives in scripts/deploy_app.ps1. Guide: docs/guides/app-updates.md
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $RepoRoot "scripts\deploy_app.ps1") @args
exit $LASTEXITCODE
