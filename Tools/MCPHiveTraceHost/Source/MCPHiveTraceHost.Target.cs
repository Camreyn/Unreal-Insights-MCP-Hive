using UnrealBuildTool;

public class MCPHiveTraceHostTarget : TargetRules
{
	public MCPHiveTraceHostTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.Latest;
		IncludeOrderVersion = EngineIncludeOrderVersion.Latest;

		ExtraModuleNames.AddRange(new[]
		{
			"MCPHiveTraceHost",
		});
	}
}
