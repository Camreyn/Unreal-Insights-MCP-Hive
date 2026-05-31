# MCP_Hive

MCP_Hive is a trace-oriented MCP aggregator intended to discover Unreal Insights `.utrace` files, extract queryable data through official Unreal Engine tooling, and expose each trace as a lightweight trace-specific MCP server.

## Current scaffold

- `IncomingInsightFiles/`: drop zone for new `.utrace` files.
- `ProcessedInsightFiles/`: immutable home for accepted `.utrace` files after processing.
- `GeneratedTraceServers/`: one generated server directory per processed trace.
- `TraceIndexes/`: SQLite indexes and metadata artifacts.
- `TraceRegistry/`: registry JSON and schema for discovered/generated trace servers.
- `Tools/ProofScripts/`: official-tool proof scripts using `UnrealInsights.exe`.
- `Tools/MCPHiveTraceHost/`: installed-engine-compatible Unreal host project with the `TraceExtract` commandlet.
- `Tools/UETraceExtractor/`: standalone `Program` target scaffold for source-built UE environments.
- `docs/`: architecture, backlog, and implementation notes.

## Confirmed local proof

The local Unreal Engine `5.7.4` install at `C:\UE5_Engine\UE_5.7\Engine` successfully:

- `SampleInsightFiles/20260528_102343.utrace`
- `SampleInsightFiles/20260528_105111.utrace`

through the direct `TraceServices` commandlet path and generated:

- `out/commandlet-20260528_102343/trace_summary.json`
- `out/commandlet-20260528_102343/trace_metadata.json`
- `out/commandlet-20260528_105111/trace_summary.json`
- `out/commandlet-20260528_105111/trace_metadata.json`
- `GeneratedTraceServers/20260528_102343/trace_index.sqlite`
- `GeneratedTraceServers/20260528_105111/trace_index.sqlite`

See:

- `Tools/MCPHiveTraceHost/run_trace_extract_commandlet.ps1`
- `Tools/build_trace_artifacts_from_summary.py`
- `Tools/process_new_traces.py`

## Current working capabilities

The prototype can currently:

- process both sample `.utrace` files end to end,
- preserve original traces in `ProcessedInsightFiles/`,
- generate one lightweight trace server per trace,
- expose trace summaries, threads, timer hotspots, warnings, frame ranges, and bounded timing-event samples,
- search across traces using trace metadata plus indexed timers/logs/threads,
- compare traces using summary metrics, hotspot overlap, slow-frame summaries, and slow-frame event signatures,
- explain spikes using real timing events captured from the slowest indexed frames,
- summarize dominant timers and dominant threads within indexed slow-frame event samples.

## Local verification UI

A no-dependency local verification app now exists for human review and validation:

- launch script: `python verification_ui.py`
- default URL: `http://127.0.0.1:8765`

The verification UI currently provides:

- trace library view from `TraceRegistry/registry.json`
- trace overview cards for duration, frames, timers, and indexed event counts
- slow-frame spike analysis with dominant timers and dominant threads
- top hotspot and slow-frame tables
- per-trace search
- cross-trace search
- side-by-side trace comparison

Current limitations:

- timing events are intentionally capped and currently focused on up to 10 slow game frames rather than the entire trace,
- SQLite is still built by Python from commandlet JSON rather than written directly by C++.

See:

- `docs/implementation_progress.md`
- `docs/commandlet_pipeline_notes.md`

## Next steps

1. Push more structured output directly from the commandlet so Python becomes a thinner packaging layer.
2. Decide whether bounded slow-frame event sampling is sufficient or whether broader event indexing is needed.
3. Move SQLite writing into the C++ extractor when practical.
4. Harden watcher retries, failure handling, and duplicate-policy behavior.
5. Promote the Python scaffolds into a full MCP wire-protocol server surface.
