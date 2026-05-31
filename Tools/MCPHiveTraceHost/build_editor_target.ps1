param(
    [Parameter(Mandatory = $false)]
    [string]$EngineRoot = "C:\UE5_Engine\UE_5.7\Engine",

    [Parameter(Mandatory = $false)]
    [string]$Configuration = "Development",

    [Parameter(Mandatory = $false)]
    [string]$Platform = "Win64"
)

$ErrorActionPreference = "Stop"

$projectPath = Join-Path $PSScriptRoot "MCPHiveTraceHost.uproject"
$ubtDll = Join-Path $EngineRoot "Binaries\DotNET\UnrealBuildTool\UnrealBuildTool.dll"

if (-not (Test-Path $projectPath)) {
    throw "uproject not found: $projectPath"
}

if (-not (Test-Path $ubtDll)) {
    throw "UnrealBuildTool.dll not found at $ubtDll"
}

Push-Location (Split-Path $EngineRoot -Parent)
try {
    dotnet $ubtDll MCPHiveTraceHostEditor $Platform $Configuration "-Project=$projectPath" -Progress
}
finally {
    Pop-Location
}

Write-Host "Editor-target build invocation complete for MCPHiveTraceHost."
