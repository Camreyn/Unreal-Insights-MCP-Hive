# Implementation Progress

This file tracks the current working state of the `.utrace` support prototype so the repo has one place that reflects what is implemented today.

## Status as of 2026-05-31

The prototype is working end to end for both bundled sample traces:

- `SampleInsightFiles/20260528_102343.utrace`
- `SampleInsightFiles/20260528_105111.utrace`

## Confirmed working

- Official Unreal `TraceServices` can read the sample `.utrace` files through the installed-engine commandlet host.
- `Tools/MCPHiveTraceHost` builds and runs `TraceExtract` successfully on this machine.
- `Tools/process_new_traces.py` can process incoming traces into generated server directories and archive the original `.utrace` files unchanged.
- `Tools/build_trace_artifacts_from_summary.py` converts commandlet JSON into:
  - `trace_metadata.json`
  - `trace_index.sqlite`
  - generated `server.py`
  - generated `README.md`
- `server.py` refreshes and exposes the trace registry, cross-trace search, and cross-trace comparison.
- Generated trace servers can answer summary, hotspot, thread, warning, frame, and bounded timing-event questions.

## Current extractor milestone

The active extractor contract is `commandlet-v4`.

Current bounded timing-event sample:

- up to `12000` indexed timing events
- covering up to `10` slow game frames
- exposed through metadata fields:
  - `timing_event_count`
  - `timing_event_frame_coverage`
  - `timing_event_frame_limit`

## Current limitations

- Timing events are still a bounded sample, not a full-trace event index.
- SQLite is still assembled by Python from commandlet-authored JSON rather than written directly from C++.
- `explain_spike` is evidence-backed now, but it is still a heuristic explanation layer rather than a full causal analyzer.
- The root `MCP_Hive` server is still a callable scaffold and not yet a full MCP wire-protocol implementation.

## Most recent improvements

- Widened event extraction from `commandlet-v3` to `commandlet-v4`.
- Added frame-event coverage and sampling-limit metadata through the registry and generated artifacts.
- Improved generated per-trace analysis so frame comparisons and spike explanations include dominant timers and dominant threads from indexed timing events.
- Fixed registry metadata so `timing_event_count` is sourced from the dedicated metadata field instead of the compatibility fallback alone.
- Added a local verification UI in `verification_ui.py` plus `ui/verification/` for browser-based human validation during development.

## Next priority steps

1. Push more structure directly out of the C++ commandlet so Python becomes a thinner packager.
2. Decide whether bounded slow-frame sampling is enough, or whether a broader event indexing mode is needed.
3. Keep hardening watcher and registry behavior for repeated ingestion, failures, and duplicate traces.
