using UnrealBuildTool;

[SupportedPlatforms(UnrealPlatformClass.Desktop)]
public class UETraceExtractorTarget : TargetRules
{
	public UETraceExtractorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Program;
		LinkType = TargetLinkType.Monolithic;
		LaunchModuleName = "UETraceExtractor";
		BuildEnvironment = TargetBuildEnvironment.Shared;

		bBuildDeveloperTools = false;
		bCompileAgainstEngine = false;
		bCompileAgainstCoreUObject = false;
		bBuildWithEditorOnlyData = false;
		bCompileICU = true;
		bIsBuildingConsoleApplication = true;
		bShouldCompileAsDLL = false;
		bHasExports = false;
		bUseLoggingInShipping = true;

		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;
	}
}
