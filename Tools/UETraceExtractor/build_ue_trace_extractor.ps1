param(
    [Parameter(Mandatory = $false)]
    [string]$EngineRoot = "C:\UE5_Engine\UE_5.7\Engine",

    [Parameter(Mandatory = $false)]
    [string]$Configuration = "Development",

    [Parameter(Mandatory = $false)]
    [string]$Platform = "Win64"
)

$ErrorActionPreference = "Stop"

$syncScript = Join-Path $PSScriptRoot "sync_to_engine.ps1"
& $syncScript -EngineRoot $EngineRoot

$ubtDll = Join-Path $EngineRoot "Binaries\DotNET\UnrealBuildTool\UnrealBuildTool.dll"
if (-not (Test-Path $ubtDll)) {
    throw "UnrealBuildTool.dll not found at $ubtDll"
}

Push-Location (Split-Path $EngineRoot -Parent)
try {
    dotnet $ubtDll UETraceExtractor $Platform $Configuration `
        -ProjectFiles `
        -Progress

    dotnet $ubtDll UETraceExtractor $Platform $Configuration `
        -Progress
}
finally {
    Pop-Location
}

Write-Host "Build invocation complete for UETraceExtractor."
