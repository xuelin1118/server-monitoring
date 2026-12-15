param(
  [string]$PythonExecutable
)

$ErrorActionPreference = "Stop"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principalCheck = New-Object Security.Principal.WindowsPrincipal($identity)
$isAdministrator = $principalCheck.IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator
)

if (-not $PythonExecutable) {
  $pythonCommand = Get-Command python -ErrorAction Stop
  $PythonExecutable = (& $pythonCommand.Source -c "import sys; print(sys.executable)").Trim()
}
if (-not $PythonExecutable) {
  throw "Python executable not found."
}

if (-not $isAdministrator) {
  $scriptPath = $PSCommandPath
  $quote = [char]34
  $arguments = '-NoProfile -ExecutionPolicy Bypass -File ' + $quote + $scriptPath + $quote + ' -PythonExecutable ' + $quote + $PythonExecutable + $quote
  $elevatedProcess = Start-Process `
    -FilePath "powershell.exe" `
    -ArgumentList $arguments `
    -Verb RunAs `
    -Wait `
    -PassThru
  exit $elevatedProcess.ExitCode
}

& $PythonExecutable -c "import mysql.connector, numpy, pandas, streamlit"
if ($LASTEXITCODE -ne 0) {
  throw "Required Python packages are missing. Install requirements.txt first."
}

$mysqlServices = @(
  Get-Service | Where-Object {
    $_.Name -match "^(MYSQL|MariaDB)" -or $_.DisplayName -match "MySQL|MariaDB"
  }
)
if ($mysqlServices.Count -ne 1) {
  throw "Could not identify exactly one local MySQL service."
}

$mysqlService = $mysqlServices[0]
Set-Service -Name $mysqlService.Name -StartupType Automatic
if ($mysqlService.Status -ne "Running") {
  Start-Service -Name $mysqlService.Name
}

$taskName = "Server Room Monitoring"
$taskUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$runnerPath = Join-Path $PSScriptRoot "run_monitoring.ps1"
$quote = [char]34
$actionArguments = '-NoProfile -ExecutionPolicy Bypass -File ' + $quote + $runnerPath + $quote + ' -PythonExecutable ' + $quote + $PythonExecutable + $quote
$action = New-ScheduledTaskAction `
  -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
  -Argument $actionArguments
$trigger = New-ScheduledTaskTrigger -AtStartup -RandomDelay (New-TimeSpan -Seconds 30)
$taskPrincipal = New-ScheduledTaskPrincipal `
  -UserId $taskUser `
  -LogonType S4U `
  -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
  -MultipleInstances IgnoreNew `
  -StartWhenAvailable `
  -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask `
  -TaskName $taskName `
  -Action $action `
  -Trigger $trigger `
  -Principal $taskPrincipal `
  -Settings $settings `
  -Description "Starts MySQL-backed server monitoring after Windows boots." `
  -Force | Out-Null

Start-ScheduledTask -TaskName $taskName

Write-Host "MySQL auto-start and the Windows startup task are configured."
Write-Host "Task name: $taskName"
Write-Host "Dashboard: http://localhost:8501"
Write-Host "Startup logs: $(Join-Path $PSScriptRoot '.runtime_logs')"
