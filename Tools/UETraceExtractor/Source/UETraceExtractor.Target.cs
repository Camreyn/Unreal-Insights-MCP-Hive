// Copyright Epic Games, Inc. All Rights Reserved.

using UnrealBuildTool;

[SupportedPlatforms(UnrealPlatformClass.Desktop)]
public class UETraceExtractorTarget : TargetRules
{
	public UETraceExtractorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Program;
		LinkType = TargetLinkType.Monolithic;
		LaunchModuleName = "UETraceExtractor";

		bBuildDeveloperTools = false;
		bCompileAgainstEngine = false;
		bCompileAgainstCoreUObject = false;
		bBuildWithEditorOnlyData = false;
		bCompileICU = true;
		bIsBuildingConsoleApplication = true;
		bShouldCompileAsDLL = false;
		bHasExports = false;
		bUseLoggingInShipping = true;
		bBuildAdditionalConsoleApp = false;
		bLegalToDistributeBinary = true;
		bGenerateProgramProject = true;

		SolutionDirectory = "Programs/UETraceExtractor";

		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
	}
}
