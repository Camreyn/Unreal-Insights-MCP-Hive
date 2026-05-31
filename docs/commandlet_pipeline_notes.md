# Commandlet Pipeline Notes

The `TraceExtract` commandlet is now the preferred official extraction path for this machine.

Why:

- it uses Unreal `TraceServices` directly,
- it works under the installed UE `5.7.4` distribution,
- it successfully processed both sample traces,
- it avoids the `UnrealInsights.exe` UI/export lifecycle issue seen on `20260528_105111.utrace`.

Primary scripts:

- [build_editor_target.ps1](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\build_editor_target.ps1)
- [run_trace_extract_commandlet.ps1](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\MCPHiveTraceHost\run_trace_extract_commandlet.ps1)
- [build_trace_artifacts_from_summary.py](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\build_trace_artifacts_from_summary.py)
- [process_new_traces.py](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\process_new_traces.py)

Recommended flow:

1. Build `MCPHiveTraceHostEditor`.
2. Run `TraceExtract` commandlet for a `.utrace`.
3. Convert `trace_summary.json` plus optional commandlet-authored `trace_metadata.json` into `trace_index.sqlite`.
4. Generate a per-trace MCP server directory.
5. Move the original `.utrace` into `ProcessedInsightFiles/`.
6. Refresh the registry.

Incoming-folder automation:

1. Drop `.utrace` files into [IncomingInsightFiles](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\IncomingInsightFiles).
2. Run `python [process_new_traces.py](C:\Users\thewo\Documents\CodexProjects\MCP_Hive\Tools\process_new_traces.py)`.
3. The script waits for stable files, runs the commandlet, builds generated servers, and archives the originals.

Current indexing notes:

- `trace_metadata.json` in each generated server is the merged, MCP-facing metadata contract.
- Frame counts are normalized from the exported `game_frames` / `render_frames` arrays, so registry counts match indexed rows.
- Cross-trace search in `server.py` now queries metadata plus indexed timers, logs, and threads.
- Cross-trace comparison now includes high-level metric deltas, shared hotspot names, and slow-frame summaries.
- `commandlet-v4` exports the full timer catalog plus a bounded `timing_events` sample focused on the slowest game frames.
- The current sample budget is up to `12000` timing events across up to `10` slow game frames.
- Generated trace servers now surface those indexed timing events in `search_events()`, `compare_frames()`, and `explain_spike()`.
- Spike explanation now reports dominant timers and dominant threads inside the indexed slow-frame sample instead of only returning raw event rows.

Still pending:

- direct SQLite emission from C++,
- broader event coverage beyond the current bounded slow-frame sample,
- richer frame-to-event attribution and narrative explanation.
