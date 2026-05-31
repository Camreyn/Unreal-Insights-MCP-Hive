param(
    [Parameter(Mandatory = $true)]
    [string]$TracePath,

    [Parameter(Mandatory = $true)]
    [string]$OutputDir,

    [Parameter(Mandatory = $false)]
    [string]$EngineRoot = "C:\UE5_Engine\UE_5.7\Engine",

    [Parameter(Mandatory = $false)]
    [switch]$MetadataOnly
)

$ErrorActionPreference = "Stop"

$uproject = Join-Path $PSScriptRoot "MCPHiveTraceHost.uproject"
$editorCmd = Join-Path $EngineRoot "Binaries\Win64\UnrealEditor-Cmd.exe"
$resolvedTracePath = (Resolve-Path $TracePath).Path
$resolvedOutputDir = [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $OutputDir))

if (-not (Test-Path $uproject)) {
    throw "uproject not found: $uproject"
}

if (-not (Test-Path $editorCmd)) {
    throw "UnrealEditor-Cmd.exe not found at $editorCmd"
}

if (-not (Test-Path $resolvedTracePath)) {
    throw "Trace file not found: $TracePath"
}

New-Item -ItemType Directory -Force -Path $resolvedOutputDir | Out-Null

$args = @(
    $uproject,
    "-run=TraceExtract",
    "-input=$resolvedTracePath",
    "-outdir=$resolvedOutputDir",
    "-unattended",
    "-nop4",
    "-nosplash",
    "-NullRHI",
    "-NoSound"
)

if ($MetadataOnly) {
    $args += "-metadataonly"
}

& $editorCmd @args

if ($LASTEXITCODE -ne 0) {
    throw "TraceExtract commandlet failed with exit code $LASTEXITCODE"
}
