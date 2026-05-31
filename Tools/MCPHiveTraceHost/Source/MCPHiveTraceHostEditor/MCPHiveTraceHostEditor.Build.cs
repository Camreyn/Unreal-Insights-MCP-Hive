using UnrealBuildTool;

public class MCPHiveTraceHostEditor : ModuleRules
{
	public MCPHiveTraceHostEditor(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new[]
		{
			"Core",
			"CoreUObject",
			"Engine",
			"Json",
			"TraceAnalysis",
			"TraceServices",
			"UnrealEd",
		});

		PrivateDependencyModuleNames.AddRange(new[]
		{
			"JsonUtilities",
			"Projects",
		});
	}
}
