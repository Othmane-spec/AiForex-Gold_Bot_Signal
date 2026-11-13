param(
    [Parameter(Mandatory = $false)]
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path,
    [Parameter(Mandatory = $false)]
    [string]$PythonExecutable = (Get-Command python).Source,
    [Parameter(Mandatory = $false)]
    [string]$TaskPrefix = 'AiForexGold'
)

$ErrorActionPreference = 'Stop'
$workerTask = "$TaskPrefix-MT5-Worker"
$telegramTask = "$TaskPrefix-Telegram"
$workingDirectory = $ProjectRoot

if (-not (Test-Path -LiteralPath $PythonExecutable)) {
    throw "Python executable not found: $PythonExecutable"
}
if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot '.env'))) {
    throw "Missing .env in project root: $ProjectRoot"
}

$actionWorker = New-ScheduledTaskAction `
    -Execute $PythonExecutable `
    -Argument '-m app.market_data.runner' `
    -WorkingDirectory $workingDirectory
$actionTelegram = New-ScheduledTaskAction `
    -Execute $PythonExecutable `
    -Argument '-m app.telegram.runner' `
    -WorkingDirectory $workingDirectory
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Days 3650)

Register-ScheduledTask -TaskName $workerTask -Action $actionWorker `
    -Trigger $trigger -Settings $settings -Force | Out-Null
Register-ScheduledTask -TaskName $telegramTask -Action $actionTelegram `
    -Trigger $trigger -Settings $settings -Force | Out-Null

Write-Output "Registered $workerTask and $telegramTask."
Write-Output 'Each task uses IgnoreNew: a second instance is not started.'
Write-Output 'Review the task Run As identity and start manually after verification.'
