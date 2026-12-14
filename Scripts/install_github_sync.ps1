param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$taskName = 'YanXiShe-GitHubSync'

if ($Uninstall) {
    & "$env:WINDIR\System32\schtasks.exe" /Delete /TN $taskName /F | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not remove the GitHub sync task.' }
    Write-Output 'Removed the per-minute GitHub sync task.'
    exit 0
}

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonw = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
$syncScript = Join-Path $PSScriptRoot 'sync_github.py'
if (-not (Test-Path -LiteralPath $pythonw) -or -not (Test-Path -LiteralPath $syncScript)) {
    throw 'Run this setup after installing the project virtual environment.'
}

$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$taskCommand = '"{0}" "{1}"' -f $pythonw, $syncScript
& "$env:WINDIR\System32\schtasks.exe" /Create /F /SC MINUTE /MO 1 /TN $taskName /TR $taskCommand /RL LIMITED /IT /RU $account | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not create the GitHub sync task.' }

& "$env:WINDIR\System32\schtasks.exe" /Run /TN $taskName | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'The task was installed but could not be started.' }

Write-Output "Installed $taskName for $account. It checks for project changes every minute while this account is signed in."
Write-Output 'The sync log is stored in %LOCALAPPDATA%\YanXiShe\git-sync.log.'
Write-Output 'To remove the task, run Scripts\install_github_sync.ps1 -Uninstall.'
