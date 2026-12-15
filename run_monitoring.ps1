param(
  [Parameter(Mandatory = $true)]
  [string]$PythonExecutable
)

$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot
$logDirectory = Join-Path $projectRoot ".runtime_logs"
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$controllerLog = Join-Path $logDirectory "startup.log"
$simulatorOutput = Join-Path $logDirectory "simulator.log"
$simulatorError = Join-Path $logDirectory "simulator-error.log"
$dashboardOutput = Join-Path $logDirectory "dashboard.log"
$dashboardError = Join-Path $logDirectory "dashboard-error.log"

function Write-ControllerLog {
  param([string]$Message)
  $line = "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $Message"
  Add-Content -Path $controllerLog -Value $line
}

function Test-MySqlReady {
  $client = New-Object System.Net.Sockets.TcpClient
  try {
    $connection = $client.BeginConnect("127.0.0.1", 3306, $null, $null)
    if (-not $connection.AsyncWaitHandle.WaitOne(1000)) {
      return $false
    }
    $client.EndConnect($connection)
    return $true
  }
  catch {
    return $false
  }
  finally {
    $client.Dispose()
  }
}

function Start-MonitoringProcess {
  param(
    [string]$Name,
    [string]$Arguments,
    [string]$OutputPath,
    [string]$ErrorPath
  )

  Write-ControllerLog "Starting $Name."
  return Start-Process `
    -FilePath $PythonExecutable `
    -ArgumentList $Arguments `
    -WorkingDirectory $projectRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $OutputPath `
    -RedirectStandardError $ErrorPath `
    -PassThru
}

Write-ControllerLog "Monitoring controller started; waiting for MySQL."

$simulatorArguments = "-u `"$projectRoot\simulate_server.py`""
$dashboardArguments = "-u -m streamlit run `"$projectRoot\app.py`" --server.headless true"

while ($true) {
  if (-not (Test-MySqlReady)) {
    Start-Sleep -Seconds 5
    continue
  }

  if (-not $simulatorProcess -or $simulatorProcess.HasExited) {
    if ($simulatorProcess) {
      Write-ControllerLog "Simulator exited with code $($simulatorProcess.ExitCode); restarting."
    }
    $simulatorProcess = Start-MonitoringProcess `
      -Name "data simulator" `
      -Arguments $simulatorArguments `
      -OutputPath $simulatorOutput `
      -ErrorPath $simulatorError
  }

  if (-not $dashboardProcess -or $dashboardProcess.HasExited) {
    if ($dashboardProcess) {
      Write-ControllerLog "Dashboard exited with code $($dashboardProcess.ExitCode); restarting."
    }
    $dashboardProcess = Start-MonitoringProcess `
      -Name "Streamlit dashboard" `
      -Arguments $dashboardArguments `
      -OutputPath $dashboardOutput `
      -ErrorPath $dashboardError
  }

  Start-Sleep -Seconds 10
}
