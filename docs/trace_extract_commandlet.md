# Trace Extract Commandlet

## Why this exists

The installed Unreal `5.7.4` build on this machine refuses custom `Program` targets, even though `TraceServices` itself is present and usable. A commandlet is the compatible path that still keeps extraction inside official Unreal C++ APIs.

## Host project

- [Tools/MCPHiveTraceHost/MCPHiveTraceHost.uproject](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\MCPHiveTraceHost.uproject)

## Important source files

- [MCPHiveTraceHostEditor.Build.cs](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\Source\MCPHiveTraceHostEditor\MCPHiveTraceHostEditor.Build.cs)
- [TraceExtractCommandlet.h](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\Source\MCPHiveTraceHostEditor\Public\Commandlets\TraceExtractCommandlet.h)
- [TraceExtractCommandlet.cpp](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\Source\MCPHiveTraceHostEditor\Private\Commandlets\TraceExtractCommandlet.cpp)

## Build

- [build_editor_target.ps1](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\build_editor_target.ps1)

Expected target:

```text
MCPHiveTraceHostEditor Win64 Development
```

## Run

- [run_trace_extract_commandlet.ps1](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\run_trace_extract_commandlet.ps1)

Expected invocation shape:

```text
UnrealEditor-Cmd.exe MCPHiveTraceHost.uproject -run=TraceExtract -input=<trace.utrace> -outdir=<dir> -unattended
```

## Output contract

Current shipped artifact:

- `trace_summary.json`

In-source next contract, ready for the next rebuild:

- `trace_summary.json`
- `trace_metadata.json`

`trace_summary.json` contains:

- session summary
- threads
- log warnings/errors
- GPU queues
- timer hotspot aggregates

`trace_metadata.json` is intended to contain:

- trace identity and source path
- engine version
- extractor version
- duration, frame, thread, queue, warning, and timer counts
- top timer hotspots

The Python packager still fills in repo-side concerns such as:

- source file SHA-256
- SQLite index generation
- generated server directory/registry updates

## Remaining follow-up

1. Rebuild the commandlet host so `trace_metadata.json` is emitted by C++.
2. Add SQLite writing directly from the extractor if an installed-engine-compatible path is acceptable.
3. Switch `MCP_Hive` ingestion fully to the commandlet pipeline.
