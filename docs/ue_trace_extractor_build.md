# UETraceExtractor Build Notes

## Why this exists

The current CSV bridge works for `20260528_102343.utrace`, but the second sample demonstrates that `UnrealInsights.exe` automation is not stable enough to be the only production ingestion path. A direct `TraceServices` program is the right next step.

## Local assumptions

- Engine root: `C:\UE5_Engine\UE_5.7\Engine`
- Engine version: `5.7.4`
- Repo root: `C:\Users\thewo\Documents\CodexProjects\MCP_Hive`

## Source locations in this repo

- [Tools/UETraceExtractor/Source](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\UETraceExtractor\Source)
- [Tools/UETraceExtractorHost](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\UETraceExtractorHost)

## Engine-program route

- [Tools/UETraceExtractor/sync_to_engine.ps1](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\UETraceExtractor\sync_to_engine.ps1)

This mirrors the source bundle into:

- `C:\UE5_Engine\UE_5.7\Engine\Source\Programs\UETraceExtractor\Source`

This route is best for a full source engine. On this machine, the installed-build rules assembly rejected a new engine-side target, so this path is currently reference-only.

## Project-target route

- [Tools/UETraceExtractorHost/UETraceExtractorHost.uproject](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\UETraceExtractorHost\UETraceExtractorHost.uproject)
- [Tools/UETraceExtractorHost/build_project_target.ps1](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\UETraceExtractorHost\build_project_target.ps1)

This is the preferred route for the local installed UE `5.7.4` environment because project rules can be compiled even when engine rules are preinstalled.

## Engine-program build script

- [Tools/UETraceExtractor/build_ue_trace_extractor.ps1](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\UETraceExtractor\build_ue_trace_extractor.ps1)

## Intended first validation

```text
UETraceExtractor.exe -input=<trace.utrace> -outdir=<dir> -metadataonly
```

Expected output:

- `trace_summary.json`

## Known gaps before first green run

- The program scaffold is written against observed UE `5.7.4` APIs, but it has not yet been compiled in this session.
- `trace_summary.json` is implemented first; SQLite writing is still pending.
- If UBT requires additional program-target flags or module dependencies, patching should happen after the first compile attempt rather than guessed up front.

## Immediate follow-up after first compile

1. Run against `20260528_102343.utrace`
2. Run against `20260528_105111.utrace`
3. Capture any API mismatches or missing dependencies
4. Add `trace_metadata.json` output in the same shape used by the current CSV bridge
5. Add SQLite writing and swap `MCP_Hive` over to the direct-reader path
