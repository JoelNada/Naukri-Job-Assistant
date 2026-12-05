<#
.SYNOPSIS
    Registers the silent Naukri Auto-Apply background service in Windows Task Scheduler.
.DESCRIPTION
    Runs `.venv\Scripts\pythonw.exe main.py` daily at 10:00 AM completely silently in the background.
    Built-in tracker logic in `main.py` ensures at most one live run completes per calendar day.
#>

param(
    [string]$TaskName = "NaukriAutoApply",
    [string]$DailyTime = "10:00"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonW = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
$MainScript = Join-Path $ProjectRoot "main.py"

if (-not (Test-Path $PythonW)) {
    throw "pythonw.exe not found at '$PythonW'. Create the .venv first."
}
if (-not (Test-Path $MainScript)) {
    throw "main.py not found at '$MainScript'."
}

$StartDate = (Get-Date).ToString("yyyy-MM-dd")
$StartBoundary = "${StartDate}T${DailyTime}:00"
$CurrentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$XmlContent = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Author>$CurrentUser</Author>
    <Description>Daily silent Naukri Auto-Apply background service.</Description>
  </RegistrationInfo>
  <Principals>
    <Principal id="Author">
      <UserId>$CurrentUser</UserId>
      <LogonType>InteractiveToken</LogonType>
    </Principal>
  </Principals>
  <Settings>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
  </Settings>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>$StartBoundary</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Actions Context="Author">
    <Exec>
      <Command>"$PythonW"</Command>
      <Arguments>"$MainScript"</Arguments>
      <WorkingDirectory>$ProjectRoot</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@

$TempXml = Join-Path $env:TEMP "$TaskName.xml"
[System.IO.File]::WriteAllText($TempXml, $XmlContent, [System.Text.Encoding]::Unicode)

try {
    # Register via schtasks /xml for clean user-level permissions + laptop-friendly battery/catch-up settings
    schtasks /create /tn $TaskName /xml $TempXml /f
} finally {
    Remove-Item $TempXml -ErrorAction SilentlyContinue
}

if ($LASTEXITCODE -eq 0) {
    Write-Host "`nSuccessfully registered background service '$TaskName' to run daily at $DailyTime." -ForegroundColor Green
    Write-Host "`nUseful commands:"
    Write-Host "  View details : schtasks /query /tn $TaskName /fo LIST /v"
    Write-Host "  Trigger now  : schtasks /run /tn $TaskName"
    Write-Host "  View log     : Get-Content .\logs\naukri_bot_`$(Get-Date -Format yyyy-MM-dd).log -Wait"
    Write-Host "  Delete task  : schtasks /delete /tn $TaskName /f"
} else {
    Write-Host "Failed to register scheduled task." -ForegroundColor Red
}
