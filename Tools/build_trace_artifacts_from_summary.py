from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "TraceIndexes" / "trace_index.schema.sql"
REGISTRY_PATH = ROOT / "TraceRegistry" / "registry.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def load_summary_json(path: Path) -> dict[str, Any]:
    for encoding in ("utf-8", "utf-8-sig", "utf-16"):
        try:
            return json.loads(path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("unknown", b"", 0, 1, f"Unable to decode summary JSON: {path}")


def load_json_file(path: Path) -> dict[str, Any]:
    for encoding in ("utf-8", "utf-8-sig", "utf-16"):
        try:
            return json.loads(path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("unknown", b"", 0, 1, f"Unable to decode JSON: {path}")


def normalize_trace_name(trace_path: Path) -> str:
    return trace_path.stem


def build_metadata(trace_name: str, trace_path: Path, summary: dict[str, Any]) -> dict[str, Any]:
    game_frame_count = len(summary.get("game_frames", [])) or summary.get("game_frame_count")
    render_frame_count = len(summary.get("render_frames", [])) or summary.get("render_frame_count")
    timing_event_count = len(summary.get("timing_events", []))
    slow_frame_event_frame_count = len({event.get("frame_index") for event in summary.get("timing_events", []) if event.get("frame_index") is not None})
    return {
        "trace_id": trace_name,
        "trace_name": trace_name,
        "source_utrace_path": str(trace_path),
        "source_sha256": file_sha256(trace_path),
        "engine_version": "5.7.4",
        "generated_at_utc": utc_now_iso(),
        "analysis_completed": summary.get("analysis_completed", False),
        "analysis_seconds": None,
        "session_duration_text": None,
        "trace_duration_seconds": summary.get("duration_seconds"),
        "thread_count_exported": len(summary.get("threads", [])),
        "cpu_thread_count": len([t for t in summary.get("threads", []) if t.get("group_name") != "GPU"]),
        "gpu_thread_rows": len([t for t in summary.get("threads", []) if t.get("group_name") == "GPU"]),
        "timer_count_exported": summary.get("timer_count"),
        "timer_stats_row_count": len(summary.get("timer_hotspots", [])),
        "gpu_queue_count": len(summary.get("gpu_queues", [])),
        "gpu_timer_count": None,
        "cpu_scope_count": timing_event_count or None,
        "timing_event_count": timing_event_count,
        "timing_event_frame_coverage": slow_frame_event_frame_count,
        "timing_event_frame_limit": None,
        "game_frame_count": game_frame_count,
        "render_frame_count": render_frame_count,
        "top_timer_hotspots": summary.get("timer_hotspots", [])[:10],
    }


def merge_metadata(
    trace_name: str,
    trace_path: Path,
    summary: dict[str, Any],
    direct_metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    metadata = build_metadata(trace_name, trace_path, summary)
    if direct_metadata:
        metadata.update({key: value for key, value in direct_metadata.items() if value is not None})

    metadata.setdefault("trace_id", trace_name)
    metadata.setdefault("trace_name", trace_name)
    metadata["source_utrace_path"] = str(trace_path)
    metadata["source_sha256"] = file_sha256(trace_path)
    metadata.setdefault("engine_version", "5.7.4")
    metadata.setdefault("generated_at_utc", utc_now_iso())
    metadata.setdefault("analysis_completed", summary.get("analysis_completed", False))
    metadata.setdefault("trace_duration_seconds", summary.get("duration_seconds"))
    metadata.setdefault("thread_count_exported", len(summary.get("threads", [])))
    metadata.setdefault("cpu_thread_count", len([t for t in summary.get("threads", []) if t.get("group_name") != "GPU"]))
    metadata.setdefault("gpu_thread_rows", len([t for t in summary.get("threads", []) if t.get("group_name") == "GPU"]))
    metadata.setdefault("timer_count_exported", summary.get("timer_count"))
    metadata.setdefault("timer_stats_row_count", len(summary.get("timer_hotspots", [])))
    metadata.setdefault("gpu_queue_count", len(summary.get("gpu_queues", [])))
    metadata["timing_event_count"] = len(summary.get("timing_events", []))
    metadata["timing_event_frame_coverage"] = len({event.get("frame_index") for event in summary.get("timing_events", []) if event.get("frame_index") is not None})
    metadata.setdefault("timing_event_frame_limit", None)
    metadata["game_frame_count"] = len(summary.get("game_frames", [])) or metadata.get("game_frame_count")
    metadata["render_frame_count"] = len(summary.get("render_frames", [])) or metadata.get("render_frame_count")
    metadata.setdefault("top_timer_hotspots", summary.get("timer_hotspots", [])[:10])
    return metadata


def write_generated_server(server_dir: Path, trace_name: str, metadata: dict[str, Any]) -> None:
    readme = f"""# Trace Server: {trace_name}

This generated trace server is backed by commandlet-generated artifacts.

Primary files:

- `trace_metadata.json`
- `trace_index.sqlite`
- `server.py`

Suggested tools:

- `get_trace_summary`
- `list_tracks`
- `list_timers`
- `list_cpu_threads`
- `list_gpu_timers`
- `get_frame_range`
- `get_slowest_frames`
- `list_frame_events`
- `get_timer_hotspots`
- `get_log_warnings`
- `search_events`
- `explain_spike`
- `compare_frames`
- `export_summary_report`
"""

    server_py = """from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
METADATA_PATH = ROOT / "trace_metadata.json"
INDEX_PATH = ROOT / "trace_index.sqlite"

def _load_metadata() -> dict:
    return json.loads(METADATA_PATH.read_text(encoding="utf-8"))

def _query(sql: str, params: tuple = ()) -> list[dict]:
    conn = sqlite3.connect(INDEX_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()

def _query_one(sql: str, params: tuple = ()) -> dict | None:
    rows = _query(sql, params)
    return rows[0] if rows else None

def _query_scalar(sql: str, params: tuple = ()):
    row = _query_one(sql, params)
    if not row:
        return None
    return next(iter(row.values()))

def _summarize_events(events: list[dict], limit: int = 5) -> dict:
    by_timer: dict[str, dict] = {}
    by_thread: dict[str, dict] = {}
    for event in events:
        timer_name = event.get("timer_name") or f"timer:{event.get('timer_id')}"
        thread_name = event.get("thread_name") or f"thread:{event.get('thread_id')}"
        duration = float(event.get("duration") or 0.0)

        timer_bucket = by_timer.setdefault(
            timer_name,
            {"name": timer_name, "event_count": 0, "total_duration": 0.0, "max_duration": 0.0},
        )
        timer_bucket["event_count"] += 1
        timer_bucket["total_duration"] += duration
        timer_bucket["max_duration"] = max(timer_bucket["max_duration"], duration)

        thread_bucket = by_thread.setdefault(
            thread_name,
            {"name": thread_name, "event_count": 0, "total_duration": 0.0, "max_duration": 0.0},
        )
        thread_bucket["event_count"] += 1
        thread_bucket["total_duration"] += duration
        thread_bucket["max_duration"] = max(thread_bucket["max_duration"], duration)

    def _top_rows(buckets: dict[str, dict]) -> list[dict]:
        return sorted(
            buckets.values(),
            key=lambda row: (row["total_duration"], row["max_duration"], row["event_count"]),
            reverse=True,
        )[:limit]

    return {
        "dominant_timers": _top_rows(by_timer),
        "dominant_threads": _top_rows(by_thread),
    }

def _frame_analysis(frame_type: str, frame_index: int) -> dict | None:
    frame = _query_one(
        "SELECT frame_type, frame_index, start_time, end_time, duration FROM frames WHERE frame_type = ? AND frame_index = ?",
        (frame_type, frame_index),
    )
    if not frame:
        return None

    frame_stats = _query_one(
        "SELECT COUNT(*) AS frame_count, AVG(duration) AS avg_duration, MAX(duration) AS max_duration FROM frames WHERE frame_type = ?",
        (frame_type,),
    ) or {}
    top_events = list_frame_events(frame_index, limit=10)
    summary = _summarize_events(top_events)
    avg_duration = frame_stats.get("avg_duration")
    ratio = None
    if avg_duration:
        ratio = frame["duration"] / avg_duration

    return {
        "frame": frame,
        "frame_stats": frame_stats,
        "frame_vs_average_ratio": ratio,
        "top_events": top_events,
        "event_summary": summary,
    }

def get_trace_summary() -> dict:
    rows = _query("SELECT * FROM trace_info LIMIT 1")
    return {"metadata": _load_metadata(), "trace_info": rows[0] if rows else None}

def list_tracks() -> list[dict]:
    return _query("SELECT thread_id AS id, name, group_name FROM threads ORDER BY name")

def list_cpu_threads() -> list[dict]:
    return _query("SELECT * FROM threads WHERE group_name IS NULL OR group_name != 'GPU' ORDER BY thread_id")

def list_timers(limit: int = 100) -> list[dict]:
    return _query("SELECT timer_id, name, total_inclusive_time, instance_count, max_inclusive_time FROM timer_stats_view ORDER BY total_inclusive_time DESC LIMIT ?", (limit,))

def list_gpu_timers(limit: int = 100) -> list[dict]:
    return _query("SELECT timer_id, name, total_inclusive_time, instance_count, max_inclusive_time FROM timer_stats_view WHERE is_gpu = 1 ORDER BY total_inclusive_time DESC LIMIT ?", (limit,))

def get_frame_range(frame_type: str = "game") -> dict:
    normalized = "render" if frame_type.lower().startswith("render") else "game"
    row = _query_one(
        "SELECT MIN(frame_index) AS min_frame_index, MAX(frame_index) AS max_frame_index, COUNT(*) AS frame_count, MIN(start_time) AS start_time, MAX(end_time) AS end_time FROM frames WHERE frame_type = ?",
        (normalized,),
    )
    return {"frame_type": normalized, "range": row}

def get_slowest_frames(frame_type: str = "game", limit: int = 10) -> list[dict]:
    normalized = "render" if frame_type.lower().startswith("render") else "game"
    return _query(
        "SELECT frame_type, frame_index, start_time, end_time, duration FROM frames WHERE frame_type = ? ORDER BY duration DESC, frame_index ASC LIMIT ?",
        (normalized, limit),
    )

def list_frame_events(frame_index: int, limit: int = 100) -> list[dict]:
    return _query(
        "SELECT * FROM timing_events_view WHERE frame_index = ? ORDER BY duration DESC, depth ASC LIMIT ?",
        (frame_index, limit),
    )

def get_timer_hotspots(limit: int = 25) -> list[dict]:
    return _query("SELECT timer_id, name, total_inclusive_time, instance_count, max_inclusive_time FROM timer_stats_view ORDER BY total_inclusive_time DESC LIMIT ?", (limit,))

def get_log_warnings(limit: int = 100) -> list[dict]:
    return _query("SELECT * FROM log_messages ORDER BY time_seconds DESC LIMIT ?", (limit,))

def search_events(query: str, limit: int = 25) -> dict:
    like = f"%{query}%"
    return {
        "timers": _query(
            "SELECT timer_id, name, total_inclusive_time, instance_count, max_inclusive_time FROM timer_stats_view WHERE name LIKE ? ORDER BY total_inclusive_time DESC LIMIT ?",
            (like, limit),
        ),
        "logs": _query(
            "SELECT message_index, time_seconds, category, verbosity, message FROM log_messages WHERE message LIKE ? OR category LIKE ? ORDER BY time_seconds DESC LIMIT ?",
            (like, like, limit),
        ),
        "threads": _query(
            "SELECT thread_id, name, group_name FROM threads WHERE name LIKE ? OR group_name LIKE ? ORDER BY name LIMIT ?",
            (like, like, limit),
        ),
        "timing_events": _query(
            '''
            SELECT *
            FROM timing_events_view
            WHERE timer_name LIKE ? OR thread_name LIKE ?
            ORDER BY duration DESC, start_time ASC
            LIMIT ?
            ''',
            (like, like, limit),
        ),
    }

def compare_frames(frame_a: int, frame_b: int, frame_type: str = "game") -> dict:
    normalized = "render" if frame_type.lower().startswith("render") else "game"
    left_analysis = _frame_analysis(normalized, frame_a)
    right_analysis = _frame_analysis(normalized, frame_b)
    left = left_analysis["frame"] if left_analysis else None
    right = right_analysis["frame"] if right_analysis else None
    duration_delta = None
    if left and right:
        duration_delta = right["duration"] - left["duration"]
    duration_ratio = None
    if left and right and left["duration"]:
        duration_ratio = right["duration"] / left["duration"]
    return {
        "frame_type": normalized,
        "left": left,
        "right": right,
        "duration_delta": duration_delta,
        "duration_ratio": duration_ratio,
        "left_top_events": left_analysis["top_events"] if left_analysis else [],
        "right_top_events": right_analysis["top_events"] if right_analysis else [],
        "left_event_summary": left_analysis["event_summary"] if left_analysis else {"dominant_timers": [], "dominant_threads": []},
        "right_event_summary": right_analysis["event_summary"] if right_analysis else {"dominant_timers": [], "dominant_threads": []},
        "left_frame_vs_average_ratio": left_analysis["frame_vs_average_ratio"] if left_analysis else None,
        "right_frame_vs_average_ratio": right_analysis["frame_vs_average_ratio"] if right_analysis else None,
    }

def explain_spike(frame_type: str = "game") -> dict:
    normalized = "render" if frame_type.lower().startswith("render") else "game"
    slowest = get_slowest_frames(frame_type=normalized, limit=1)
    hotspots = get_timer_hotspots(limit=5)
    warnings = []
    frame_analysis = None
    if slowest:
        frame = slowest[0]
        frame_analysis = _frame_analysis(normalized, frame["frame_index"])
        warnings = _query(
            "SELECT message_index, time_seconds, category, verbosity, message FROM log_messages WHERE time_seconds BETWEEN ? AND ? ORDER BY time_seconds DESC LIMIT 10",
            (frame["start_time"], frame["end_time"]),
        )
    top_frame_events = frame_analysis["top_events"] if frame_analysis else []
    return {
        "frame_type": normalized,
        "slowest_frame": slowest[0] if slowest else None,
        "frame_stats": frame_analysis["frame_stats"] if frame_analysis else None,
        "frame_vs_average_ratio": frame_analysis["frame_vs_average_ratio"] if frame_analysis else None,
        "top_hotspots": hotspots,
        "warnings_during_frame": warnings,
        "top_frame_events": top_frame_events,
        "event_summary": frame_analysis["event_summary"] if frame_analysis else {"dominant_timers": [], "dominant_threads": []},
        "explanation": "Summary based on the slowest indexed frame, aggregate timer hotspots, warnings that overlap the frame window, and dominant timing events captured for that frame."
    }

def export_summary_report() -> str:
    summary = get_trace_summary()
    metadata = summary.get("metadata", {})
    hotspots = get_timer_hotspots(limit=5)
    slowest = get_slowest_frames(limit=5)
    frame_analysis = _frame_analysis("game", slowest[0]["frame_index"]) if slowest else None
    top_frame_events = frame_analysis["top_events"][:5] if frame_analysis else []
    lines = [
        f"# Trace Summary: {metadata.get('trace_name', ROOT.name)}",
        "",
        f"- Duration (s): {metadata.get('trace_duration_seconds')}",
        f"- CPU thread count: {metadata.get('cpu_thread_count')}",
        f"- GPU queue count: {metadata.get('gpu_queue_count')}",
        f"- Timer count: {metadata.get('timer_count_exported')}",
        f"- Game frame count: {metadata.get('game_frame_count')}",
        f"- Indexed timing events: {metadata.get('cpu_scope_count')}",
        f"- Slow-frame event coverage: {metadata.get('timing_event_frame_coverage')}",
        f"- Slow-frame sampling limit: {metadata.get('timing_event_frame_limit')}",
        "",
        "## Slowest Frames",
    ]
    for frame in slowest:
        lines.append(f"- Frame {frame['frame_index']}: {frame['duration']:.6f}s")
    lines.append("")
    lines.append("## Timer Hotspots")
    for timer in hotspots:
        lines.append(f"- {timer['name']}: total={timer['total_inclusive_time']:.6f}s max={timer['max_inclusive_time']:.6f}s")
    if top_frame_events:
        lines.append("")
        lines.append("## Top Events In Slowest Frame")
        for event in top_frame_events:
            lines.append(
                f"- {event.get('thread_name') or event['thread_id']} :: {event.get('timer_name') or event['timer_id']}: {event['duration']:.6f}s depth={event['depth']}"
            )
    if frame_analysis:
        lines.append("")
        lines.append("## Dominant Timers In Slowest Frame")
        for timer in frame_analysis["event_summary"]["dominant_timers"][:5]:
            lines.append(
                f"- {timer['name']}: total={timer['total_duration']:.6f}s events={timer['event_count']} max={timer['max_duration']:.6f}s"
            )
        lines.append("")
        lines.append("## Dominant Threads In Slowest Frame")
        for thread in frame_analysis["event_summary"]["dominant_threads"][:5]:
            lines.append(
                f"- {thread['name']}: total={thread['total_duration']:.6f}s events={thread['event_count']} max={thread['max_duration']:.6f}s"
            )
    return "\\n".join(lines)

if __name__ == "__main__":
    print(json.dumps(get_trace_summary(), indent=2))
"""

    (server_dir / "README.md").write_text(readme, encoding="utf-8")
    (server_dir / "server.py").write_text(server_py, encoding="utf-8")
    (server_dir / "trace_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def refresh_registry(generated_root: Path) -> None:
    traces = []
    for server_dir in sorted(p for p in generated_root.iterdir() if p.is_dir()):
        metadata_path = server_dir / "trace_metadata.json"
        index_path = server_dir / "trace_index.sqlite"
        readme_path = server_dir / "README.md"
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            trace_id = metadata.get("trace_id", server_dir.name)
            trace_name = metadata.get("trace_name", server_dir.name)
            source_utrace_path = metadata.get("source_utrace_path", "")
            source_sha256 = metadata.get("source_sha256")
            engine_version = metadata.get("engine_version")
            extractor_version = metadata.get("extractor_version", "commandlet-v1")
            timing_event_count = metadata.get("timing_event_count", metadata.get("cpu_scope_count"))
            timing_event_frame_coverage = metadata.get("timing_event_frame_coverage")
            timing_event_frame_limit = metadata.get("timing_event_frame_limit")
            game_frame_count = metadata.get("game_frame_count")
            render_frame_count = metadata.get("render_frame_count")
            warning_count = metadata.get("warning_count")
        else:
            trace_id = server_dir.name
            trace_name = server_dir.name
            source_utrace_path = ""
            source_sha256 = None
            engine_version = None
            extractor_version = "commandlet-v1"
            timing_event_count = None
            timing_event_frame_coverage = None
            timing_event_frame_limit = None
            game_frame_count = None
            render_frame_count = None
            warning_count = None

        traces.append(
            {
                "trace_id": trace_id,
                "trace_name": trace_name,
                "source_utrace_path": source_utrace_path,
                "source_sha256": source_sha256,
                "status": "ready" if metadata_path.exists() and index_path.exists() else "discovered",
                "server_dir": str(server_dir),
                "metadata_path": str(metadata_path),
                "index_path": str(index_path),
                "readme_path": str(readme_path),
                "engine_version": engine_version,
                "extractor_version": extractor_version,
                "game_frame_count": game_frame_count,
                "render_frame_count": render_frame_count,
                "timing_event_count": timing_event_count,
                "timing_event_frame_coverage": timing_event_frame_coverage,
                "timing_event_frame_limit": timing_event_frame_limit,
                "warning_count": warning_count,
                "created_at_utc": utc_now_iso(),
                "updated_at_utc": utc_now_iso(),
            }
        )

    payload = {"version": 1, "generated_at_utc": utc_now_iso(), "traces": traces}
    REGISTRY_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def build(
    trace_path: Path,
    summary_path: Path,
    generated_root: Path,
    trace_indexes_root: Path,
    metadata_path: Path | None = None,
) -> dict[str, Any]:
    trace_name = normalize_trace_name(trace_path)
    summary = load_summary_json(summary_path)
    direct_metadata = load_json_file(metadata_path) if metadata_path and metadata_path.exists() else None
    metadata = merge_metadata(trace_name, trace_path, summary, direct_metadata)

    server_dir = generated_root / trace_name
    server_dir.mkdir(parents=True, exist_ok=True)
    db_path = server_dir / "trace_index.sqlite"
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO trace_info (
                trace_id, trace_name, source_utrace_path, source_sha256, engine_version,
                trace_duration_seconds, cpu_thread_count, gpu_queue_count, timer_count, frame_count, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                metadata["trace_id"],
                metadata["trace_name"],
                metadata["source_utrace_path"],
                metadata["source_sha256"],
                metadata["engine_version"],
                metadata["trace_duration_seconds"],
                metadata["cpu_thread_count"],
                metadata["gpu_queue_count"],
                metadata["timer_count_exported"],
                metadata["game_frame_count"],
                metadata["generated_at_utc"],
            ),
        )

        conn.executemany(
            "INSERT OR REPLACE INTO threads(thread_id, name, group_name) VALUES (?, ?, ?)",
            [
                (thread.get("thread_id"), thread.get("name"), thread.get("group_name"))
                for thread in summary.get("threads", [])
            ],
        )

        conn.executemany(
            "INSERT OR REPLACE INTO gpu_queues(queue_id, gpu_index, queue_index, queue_type, name, display_name) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    queue.get("queue_id"),
                    queue.get("gpu_index"),
                    queue.get("queue_index"),
                    queue.get("queue_type"),
                    queue.get("name"),
                    queue.get("display_name"),
                )
                for queue in summary.get("gpu_queues", [])
            ],
        )

        timer_rows = []
        timer_stat_rows = []
        for hotspot in summary.get("timer_hotspots", []):
            timer_id = hotspot.get("timer_id")
            name = hotspot.get("timer_name")
            timer_rows.append((timer_id, "GPU" if name and "GPU" in name else "CPU", name, None, None))
            timer_stat_rows.append(
                (
                    timer_id,
                    hotspot.get("instance_count"),
                    hotspot.get("total_inclusive_time"),
                    None,
                    hotspot.get("max_inclusive_time"),
                    None,
                    None,
                    None,
                )
            )

        timer_catalog_rows = [
            (
                timer.get("timer_id"),
                timer.get("timer_type"),
                timer.get("name"),
                timer.get("source_file") or None,
                timer.get("source_line"),
            )
            for timer in summary.get("timers", [])
        ]
        if timer_catalog_rows:
            conn.executemany(
                "INSERT OR REPLACE INTO timers(timer_id, timer_type, name, source_file, source_line) VALUES (?, ?, ?, ?, ?)",
                timer_catalog_rows,
            )
        elif timer_rows:
            conn.executemany(
                "INSERT OR REPLACE INTO timers(timer_id, timer_type, name, source_file, source_line) VALUES (?, ?, ?, ?, ?)",
                timer_rows,
            )
        conn.executemany(
            """
            INSERT OR REPLACE INTO timer_stats(
                timer_id, instance_count, total_inclusive_time, average_inclusive_time,
                max_inclusive_time, total_exclusive_time, average_exclusive_time, max_exclusive_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            timer_stat_rows,
        )

        frame_rows = []
        for frame_type, summary_key in (("game", "game_frames"), ("render", "render_frames")):
            for frame in summary.get(summary_key, []):
                frame_rows.append(
                    (
                        frame_type,
                        frame.get("frame_index"),
                        frame.get("start_time"),
                        frame.get("end_time"),
                        frame.get("duration"),
                    )
                )
        if frame_rows:
            conn.executemany(
                "INSERT OR REPLACE INTO frames(frame_type, frame_index, start_time, end_time, duration) VALUES (?, ?, ?, ?, ?)",
                frame_rows,
            )

        timing_event_rows = [
            (
                event.get("thread_id"),
                event.get("timer_id"),
                event.get("start_time"),
                event.get("end_time"),
                event.get("duration"),
                event.get("depth"),
                event.get("frame_index"),
            )
            for event in summary.get("timing_events", [])
        ]
        if timing_event_rows:
            conn.executemany(
                """
                INSERT INTO timing_events(
                    thread_id, timer_id, start_time, end_time, duration, depth, frame_index
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                timing_event_rows,
            )

        conn.executemany(
            "INSERT OR REPLACE INTO log_messages(message_index, time_seconds, category, verbosity, source_file, source_line, message) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    idx,
                    warning.get("time_seconds", 0.0),
                    warning.get("category"),
                    str(warning.get("verbosity")),
                    None,
                    None,
                    warning.get("message"),
                )
                for idx, warning in enumerate(summary.get("log_warnings", []))
            ],
        )

        conn.execute("DROP VIEW IF EXISTS timer_stats_view")
        conn.execute(
            """
            CREATE VIEW timer_stats_view AS
            SELECT
                timers.timer_id AS timer_id,
                timers.name AS name,
                CASE WHEN timers.timer_type = 'GPU' THEN 1 ELSE 0 END AS is_gpu,
                timer_stats.instance_count AS instance_count,
                timer_stats.total_inclusive_time AS total_inclusive_time,
                timer_stats.max_inclusive_time AS max_inclusive_time
            FROM timers
            LEFT JOIN timer_stats ON timer_stats.timer_id = timers.timer_id
            """
        )
        conn.execute("DROP VIEW IF EXISTS timing_events_view")
        conn.execute(
            """
            CREATE VIEW timing_events_view AS
            SELECT
                timing_events.thread_id AS thread_id,
                threads.name AS thread_name,
                timing_events.timer_id AS timer_id,
                timers.name AS timer_name,
                timing_events.start_time AS start_time,
                timing_events.end_time AS end_time,
                timing_events.duration AS duration,
                timing_events.depth AS depth,
                timing_events.frame_index AS frame_index
            FROM timing_events
            LEFT JOIN timers ON timers.timer_id = timing_events.timer_id
            LEFT JOIN threads ON threads.thread_id = timing_events.thread_id
            """
        )

        conn.executemany(
            "INSERT OR REPLACE INTO trace_metadata(key, value) VALUES (?, ?)",
            [
                (key, json.dumps(value) if isinstance(value, (list, dict)) else str(value))
                for key, value in metadata.items()
            ],
        )

        conn.commit()
    finally:
        conn.close()

    write_generated_server(server_dir, trace_name, metadata)
    if metadata_path and metadata_path.exists():
        shutil.copy2(metadata_path, server_dir / "trace_metadata.commandlet.json")
    shutil.copy2(summary_path, server_dir / "trace_summary.json")
    central_db_path = trace_indexes_root / f"{trace_name}.commandlet.sqlite"
    if central_db_path.exists():
        central_db_path.unlink()
    central_db_path.write_bytes(db_path.read_bytes())

    refresh_registry(generated_root)
    return {
        "trace_name": trace_name,
        "server_dir": str(server_dir),
        "sqlite_path": str(db_path),
        "metadata_path": str(server_dir / "trace_metadata.json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build MCP_Hive artifacts from commandlet-produced trace_summary.json output.")
    parser.add_argument("--trace", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--generated-root", type=Path, default=ROOT / "GeneratedTraceServers")
    parser.add_argument("--trace-indexes-root", type=Path, default=ROOT / "TraceIndexes")
    args = parser.parse_args()

    result = build(
        trace_path=args.trace.resolve(),
        summary_path=args.summary.resolve(),
        metadata_path=args.metadata.resolve() if args.metadata else None,
        generated_root=args.generated_root.resolve(),
        trace_indexes_root=args.trace_indexes_root.resolve(),
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
