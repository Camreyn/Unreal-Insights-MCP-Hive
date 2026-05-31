# UETraceExtractor

`UETraceExtractor.exe` is the planned direct-reader bridge for Unreal Insights `.utrace` files.

This source bundle targets Unreal Engine `5.7.4` `TraceServices` directly so trace extraction no longer depends on `UnrealInsights.exe` staying alive long enough to execute export commands.

## What is included now

- Unreal `Program` target scaffold
- module build rules
- console entry point
- initial extractor flow:
  - analyze a `.utrace` file via `TraceServices`
  - read summary, threads, frame counts, GPU queues, timers, timer hotspots, and warning/error logs
  - write `trace_summary.json`

## Source bundle layout

This repo stores the source in a shape that mirrors Unreal's expected program layout:

```text
Tools/UETraceExtractor/Source/
  UETraceExtractor.Target.cs
  UETraceExtractor/
    UETraceExtractor.Build.cs
    Private/
      UETraceExtractorMain.cpp
      UETraceExtractorEntry.cpp
      UETraceExtractorRun.cpp
      UETraceExtractorRun.h
```

When synced into the engine tree, it should land at:

```text
<EngineRoot>/Source/Programs/UETraceExtractor/Source/...
```

## Expected first output

```text
trace_summary.json
```

The first version intentionally writes JSON only. SQLite emission should be the next increment once the direct-reader path compiles and runs reliably on both sample traces.

## Build strategy

Because Unreal program targets are easiest to build from inside the engine-recognized source tree, this repo also includes helper scripts that:

1. sync this source bundle into `Engine/Source/Programs/UETraceExtractor`
2. invoke `UnrealBuildTool`

## Proposed CLI

```text
UETraceExtractor.exe -input=<trace.utrace> -outdir=<dir>
UETraceExtractor.exe -input=<trace.utrace> -outdir=<dir> -metadataonly
UETraceExtractor.exe -input=<trace.utrace> -outdir=<dir> -compactjson
```

## Next steps

1. Sync into the local UE `5.7.4` source tree.
2. Build `UETraceExtractor.exe`.
3. Run it against both sample traces.
4. Extend output from `trace_summary.json` to:
   - `trace_metadata.json`
   - `trace_index.sqlite`
5. Replace the current CSV bridge in `MCP_Hive` with this direct-reader path.
