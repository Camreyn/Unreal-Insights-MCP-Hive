// Copyright Epic Games, Inc. All Rights Reserved.

using UnrealBuildTool;

public class UETraceExtractor : ModuleRules
{
	public UETraceExtractor(ReadOnlyTargetRules Target) : base(Target)
	{
		PublicDependencyModuleNames.AddRange(
			new[]
			{
				"Core",
				"Json",
				"Projects",
				"TraceAnalysis",
				"TraceServices",
			});

		PrivateDependencyModuleNames.AddRange(
			new[]
			{
				"ApplicationCore",
				"CoreUObject",
				"JsonUtilities",
				"Launch",
			});

		PrivateIncludePathModuleNames.AddRange(
			new[]
			{
				"Launch",
			});
	}
}
