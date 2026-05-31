# Unreal Insights `.utrace` Support Plan

## Goal

Add a supported pipeline for:

1. accepting Unreal Insights `.utrace` files,
2. extracting structured metadata and timing data with official Unreal tooling,
3. building compact query indexes,
4. generating one lightweight trace-specific MCP server per trace,
5. exposing those generated servers through `MCP_Hive`.

## Confirmed

- Unreal documents `.utrace` as the on-disk trace format used by Unreal Insights.
- Unreal ships `UnrealInsights.exe` with headless analysis and export commands.
- Unreal source in `TraceServices` exposes file-based analysis APIs:
  - `Analyze(const TCHAR* SessionUri)`
  - `StartAnalysis(const TCHAR* SessionUri)`
- The local UE `5.7.4` install can analyze `SampleInsightFiles/20260528_102343.utrace`.
- The official response-file export path works locally.
- The installed-engine `TraceExtract` commandlet path now processes both bundled sample traces successfully.

## Implemented prototype pieces

- installed-engine-compatible Unreal host project with `TraceExtract` commandlet
- SQLite schema population and generated per-trace `trace_index.sqlite`
- generated trace-server template and registry refresh
- incoming-folder processing pipeline and archive flow
- bounded slow-frame timing-event indexing

## Still to implement

- direct SQLite emission from C++
- broader-than-bounded event indexing mode
- final MCP wire-protocol server surface

## Design principles

- Prefer official APIs over binary reverse engineering.
- Preserve original `.utrace` files unchanged.
- Keep per-trace servers lightweight and index-backed.
- Avoid loading full trace event sets into memory when summary/index queries are enough.
- Treat `UnrealInsights.exe` export mode as the bootstrap path, and `UETraceExtractor.exe` as the long-term production path.

## Target outputs per trace

- `trace_metadata.json`
- `trace_index.sqlite`
- generated `server.py`
- `README.md`

## Suggested extraction tiers

### Tier 1

- trace summary
- threads
- frames
- timers
- aggregated timer statistics
- GPU queues
- log warnings/errors

### Tier 2

- filtered timing events
- hotspot intervals
- per-frame summaries
- spike explanation heuristics

### Tier 3

- cross-trace comparisons
- anomaly clustering
- derived report generation

## Phase checklist

### Phase 1

Research and confirm official `.utrace` parsing options.

### Phase 2

Create a proof-of-concept parser/exporter for:

- `SampleInsightFiles/20260528_102343.utrace`

### Phase 3

Export metadata and timing summaries to JSON/SQLite.

### Phase 4

Generate one trace-specific MCP server from indexed data.

### Phase 5

Make `MCP_Hive` discover and list generated trace servers.

### Phase 6

Process both sample traces.

### Phase 7

Add incoming-folder watch and automatic generation.

## Current milestone snapshot

The working prototype is currently at:

- Phase 6 complete for the two bundled sample traces
- Phase 7 partially complete through scripted ingestion and processing
- bounded event-aware spike analysis live through generated SQLite-backed trace servers

See `docs/implementation_progress.md` for the up-to-date implementation snapshot.
