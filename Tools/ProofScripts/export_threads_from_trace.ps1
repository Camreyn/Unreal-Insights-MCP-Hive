param(
    [Parameter(Mandatory = $true)]
    [string]$TracePath,

    [Parameter(Mandatory = $false)]
    [string]$EngineRoot = "C:\UE5_Engine\UE_5.7\Engine",

    [Parameter(Mandatory = $false)]
    [string]$OutputDir = "$(Split-Path -Parent $PSCommandPath)\..\..\out"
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

$threadsCsv = Join-Path $OutputDir "Threads.csv"
$logPath = Join-Path $OutputDir "insights_cmd.log"
$rspPath = Join-Path $OutputDir "export_threads.rsp"

$forwardThreadsCsv = $threadsCsv.Replace("\", "/")
Set-Content -Path $rspPath -Value "TimingInsights.ExportThreads $forwardThreadsCsv"

& $insightsExe `
    "-OpenTraceFile=$TracePath" `
    "-ABSLOG=$logPath" `
    -AutoQuit `
    -NoUI `
    "-ExecOnAnalysisCompleteCmd=@=$rspPath" `
    -log

Write-Host "Trace export complete."
Write-Host "Threads CSV: $threadsCsv"
Write-Host "Log: $logPath"
