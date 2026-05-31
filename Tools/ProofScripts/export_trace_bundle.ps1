param(
    [Parameter(Mandatory = $true)]
    [string]$TracePath,

    [Parameter(Mandatory = $false)]
    [string]$EngineRoot = "C:\UE5_Engine\UE_5.7\Engine",

    [Parameter(Mandatory = $false)]
    [string]$OutputDir = "$(Split-Path -Parent $PSCommandPath)\..\..\out\bundle",

    [Parameter(Mandatory = $false)]
    [switch]$IncludeTimingEvents
)

$ErrorActionPreference = "Stop"

$insightsExe = Join-Path $EngineRoot "Binaries\Win64\UnrealInsights.exe"
if (-not (Test-Path $insightsExe)) {
    throw "UnrealInsights.exe not found at $insightsExe"
}

if (-not (Test-Path $TracePath)) {
    throw "Trace file not found: $TracePath"
}

New-Item -ItemType Directory -Force $OutputDir | Out-Null

$threadsCsv = (Join-Path $OutputDir "Threads.csv").Replace("\", "/")
$timersCsv = (Join-Path $OutputDir "Timers.csv").Replace("\", "/")
$timerStatsCsv = (Join-Path $OutputDir "TimerStatistics.csv").Replace("\", "/")
$logPath = Join-Path $OutputDir "insights_cmd.log"
$rspPath = Join-Path $OutputDir "export_bundle.rsp"

$rspLines = @(
    "TimingInsights.ExportThreads $threadsCsv",
    "TimingInsights.ExportTimers $timersCsv",
    "TimingInsights.ExportTimerStatistics $timerStatsCsv -threads=* -timers=* -columns=*"
)

if ($IncludeTimingEvents) {
    $timingEventsCsv = (Join-Path $OutputDir "TimingEvents.csv").Replace("\", "/")
    $rspLines += "TimingInsights.ExportTimingEvents $timingEventsCsv -columns=ThreadId,ThreadName,TimerId,TimerName,StartTime,EndTime,Duration,Depth -threads=* -timers=*"
}

Set-Content -Path $rspPath -Value $rspLines

& $insightsExe `
    "-OpenTraceFile=$TracePath" `
    "-ABSLOG=$logPath" `
    -AutoQuit `
    -NoUI `
    "-ExecOnAnalysisCompleteCmd=@=$rspPath" `
    -log

Write-Host "Bundle export complete."
Write-Host "Output directory: $OutputDir"
