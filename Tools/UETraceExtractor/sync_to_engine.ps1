param(
    [Parameter(Mandatory = $false)]
    [string]$EngineRoot = "C:\UE5_Engine\UE_5.7\Engine"
)

$ErrorActionPreference = "Stop"

$sourceRoot = Join-Path $PSScriptRoot "Source"
$targetRoot = Join-Path $EngineRoot "Source\Programs\UETraceExtractor\Source"

if (-not (Test-Path $EngineRoot)) {
    throw "Engine root not found: $EngineRoot"
}

New-Item -ItemType Directory -Force $targetRoot | Out-Null

robocopy $sourceRoot $targetRoot /MIR /R:1 /W:1 | Out-Null

Write-Host "Synced UETraceExtractor sources to $targetRoot"
