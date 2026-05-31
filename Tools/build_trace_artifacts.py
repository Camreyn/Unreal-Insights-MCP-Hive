from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sqlite3
from dataclasses import dataclass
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


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_log_summary(log_path: Path) -> dict[str, Any]:
    text = log_path.read_text(encoding="utf-8", errors="replace")
    summary: dict[str, Any] = {
        "analysis_completed": False,
        "analysis_seconds": None,
        "session_duration_text": None,
        "cpu_thread_count": None,
        "timer_count": None,
        "cpu_scope_count": None,
        "gpu_queue_count": None,
        "gpu_timer_count": None,
    }

    for line in text.splitlines():
        if "TraceInsights: Analysis has completed in " in line:
            summary["analysis_completed"] = True
            try:
                segment = line.split("Analysis has completed in ", 1)[1]
                summary["analysis_seconds"] = float(segment.split("s", 1)[0])
            except (ValueError, IndexError):
                pass
            if "session duration:" in line:
                summary["session_duration_text"] = line.split("session duration:", 1)[1].rstrip(").").strip()
        elif "[CpuProfiler] Analysis completed (" in line:
            payload = line.split("[CpuProfiler] Analysis completed (", 1)[1].rstrip(").")
            parts = [part.strip() for part in payload.split(",")]
            for part in parts:
                if part.endswith(" threads"):
                    summary["cpu_thread_count"] = int(part.split()[0])
                elif part.endswith(" timers"):
                    summary["timer_count"] = int(part.split()[0])
                elif part.endswith(" scopes"):
                    summary["cpu_scope_count"] = int(part.split()[0])
        elif "[GpuProfiler] Analysis completed (" in line:
            payload = line.split("[GpuProfiler] Analysis completed (", 1)[1].rstrip(").")
            parts = [part.strip() for part in payload.split(",")]
            for part in parts:
                if part.endswith(" queues"):
                    summary["gpu_queue_count"] = int(part.split()[0])
                elif part.endswith(" timers"):
                    summary["gpu_timer_count"] = int(part.split()[0])

    return summary


def timer_type_from_row(row: dict[str, str]) -> str:
    raw = row.get("Type", "").strip()
    return raw or "Unknown"


@dataclass
class BuildInputs:
    trace_path: Path
    export_dir: Path
    generated_root: Path
    processed_root: Path
    trace_indexes_root: Path


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def normalize_trace_name(trace_path: Path) -> str:
    return trace_path.stem


def build_metadata(trace_name: str, trace_path: Path, log_summary: dict[str, Any], threads: list[dict[str, str]], timers: list[dict[str, str]], timer_stats: list[dict[str, str]]) -> dict[str, Any]:
    generated_at = utc_now_iso()
    gpu_threads = [row for row in threads if row.get("Group") == "GPU"]
    return {
        "trace_id": trace_name,
        "trace_name": trace_name,
        "source_utrace_path": str(trace_path),
        "source_sha256": file_sha256(trace_path),
        "engine_version": "5.7.4",
        "generated_at_utc": generated_at,
        "analysis_completed": log_summary["analysis_completed"],
        "analysis_seconds": log_summary["analysis_seconds"],
        "session_duration_text": log_summary["session_duration_text"],
        "thread_count_exported": len(threads),
        "cpu_thread_count": log_summary["cpu_thread_count"],
        "gpu_thread_rows": len(gpu_threads),
        "timer_count_exported": len(timers),
        "timer_stats_row_count": len(timer_stats),
        "gpu_queue_count": log_summary["gpu_queue_count"],
        "gpu_timer_count": log_summary["gpu_timer_count"],
        "cpu_scope_count": log_summary["cpu_scope_count"],
        "top_timer_hotspots": [],
    }


def to_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(float(value))


def to_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def insert_rows(conn: sqlite3.Connection, metadata: dict[str, Any], threads: list[dict[str, str]], timers: list[dict[str, str]], timer_stats: list[dict[str, str]]) -> list[dict[str, Any]]:
    timer_name_to_id: dict[str, int] = {}
    for row in timers:
        name = row.get("Name")
        timer_id = to_int(row.get("Id"))
        if name and timer_id is not None and name not in timer_name_to_id:
            timer_name_to_id[name] = timer_id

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
            None,
            metadata["cpu_thread_count"],
            metadata["gpu_queue_count"],
            metadata["timer_count_exported"],
            None,
            metadata["generated_at_utc"],
        ),
    )

    conn.executemany(
        "INSERT OR REPLACE INTO threads(thread_id, name, group_name) VALUES (?, ?, ?)",
        [(to_int(row.get("Id")), row.get("Name"), row.get("Group")) for row in threads],
    )

    gpu_rows = []
    for row in threads:
        if row.get("Group") != "GPU":
            continue
        name = row.get("Name") or ""
        gpu_rows.append((to_int(row.get("Id")), None, None, None, name, name))
    conn.executemany(
        "INSERT OR REPLACE INTO gpu_queues(queue_id, gpu_index, queue_index, queue_type, name, display_name) VALUES (?, ?, ?, ?, ?, ?)",
        gpu_rows,
    )

    conn.executemany(
        "INSERT OR REPLACE INTO timers(timer_id, timer_type, name, source_file, source_line) VALUES (?, ?, ?, ?, ?)",
        [
            (
                to_int(row.get("Id")),
                timer_type_from_row(row),
                row.get("Name"),
                row.get("File"),
                to_int(row.get("Line")),
            )
            for row in timers
        ],
    )

    hotspot_rows: list[dict[str, Any]] = []
    stats_insert_rows = []
    for row in timer_stats:
        timer_name = row.get("TimerName") or row.get("Name")
        timer_id = to_int(row.get("TimerId") or row.get("Id"))
        if timer_id is None and timer_name:
            timer_id = timer_name_to_id.get(timer_name)
        if timer_id is None:
            continue

        total_inclusive = to_float(row.get("TotalInclTime") or row.get("TotalInclusiveTime") or row.get("Incl"))
        avg_inclusive = to_float(row.get("AverageInclTime") or row.get("AverageInclusiveTime") or row.get("I.Avg"))
        max_inclusive = to_float(row.get("MaxInclTime") or row.get("MaxInclusiveTime") or row.get("I.Max"))
        total_exclusive = to_float(row.get("TotalExclTime") or row.get("TotalExclusiveTime") or row.get("Excl"))
        avg_exclusive = to_float(row.get("AverageExclTime") or row.get("AverageExclusiveTime") or row.get("E.Avg"))
        max_exclusive = to_float(row.get("MaxExclTime") or row.get("MaxExclusiveTime") or row.get("E.Max"))
        instance_count = to_int(row.get("InstanceCount") or row.get("Count"))

        stats_insert_rows.append(
            (
                timer_id,
                instance_count,
                total_inclusive,
                avg_inclusive,
                max_inclusive,
                total_exclusive,
                avg_exclusive,
                max_exclusive,
            )
        )

        hotspot_rows.append(
            {
                "timer_id": timer_id,
                "timer_name": timer_name,
                "instance_count": instance_count,
                "total_inclusive_time": total_inclusive,
                "max_inclusive_time": max_inclusive,
            }
        )

    conn.executemany(
        """
        INSERT OR REPLACE INTO timer_stats(
            timer_id, instance_count, total_inclusive_time, average_inclusive_time,
            max_inclusive_time, total_exclusive_time, average_exclusive_time, max_exclusive_time
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        stats_insert_rows,
    )

    return sorted(
        [row for row in hotspot_rows if row["total_inclusive_time"] is not None],
        key=lambda item: item["total_inclusive_time"],
        reverse=True,
    )[:25]


SERVER_TEMPLATE = """from __future__ import annotations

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


def get_trace_summary() -> dict:
    metadata = _load_metadata()
    rows = _query("SELECT * FROM trace_info LIMIT 1")
    return {"metadata": metadata, "trace_info": rows[0] if rows else None}


def list_cpu_threads() -> list[dict]:
    return _query("SELECT * FROM threads WHERE group_name IS NULL OR group_name != 'GPU' ORDER BY thread_id")


def list_tracks() -> list[dict]:
    return _query("SELECT thread_id AS id, name, group_name AS group_name FROM threads ORDER BY name")


def list_timers(limit: int = 200) -> list[dict]:
    return _query(
        \"\"\"
        SELECT timers.timer_id, timers.timer_type, timers.name, timer_stats.instance_count, timer_stats.total_inclusive_time
        FROM timers
        LEFT JOIN timer_stats ON timer_stats.timer_id = timers.timer_id
        ORDER BY COALESCE(timer_stats.total_inclusive_time, 0) DESC, timers.timer_id
        LIMIT ?
        \"\"\",
        (limit,),
    )


def list_gpu_timers(limit: int = 100) -> list[dict]:
    return _query(
        \"\"\"
        SELECT timers.timer_id, timers.name, timer_stats.instance_count, timer_stats.total_inclusive_time
        FROM timers
        LEFT JOIN timer_stats ON timer_stats.timer_id = timers.timer_id
        WHERE timers.timer_type LIKE 'GPU%'
        ORDER BY COALESCE(timer_stats.total_inclusive_time, 0) DESC, timers.timer_id
        LIMIT ?
        \"\"\",
        (limit,),
    )


def get_timer_hotspots(limit: int = 25) -> list[dict]:
    return _query(
        \"\"\"
        SELECT timers.timer_id, timers.name, timer_stats.instance_count, timer_stats.total_inclusive_time,
               timer_stats.average_inclusive_time, timer_stats.max_inclusive_time
        FROM timer_stats
        JOIN timers ON timers.timer_id = timer_stats.timer_id
        ORDER BY COALESCE(timer_stats.total_inclusive_time, 0) DESC, timers.timer_id
        LIMIT ?
        \"\"\",
        (limit,),
    )


def get_log_warnings(limit: int = 100) -> list[dict]:
    return _query(
        \"\"\"
        SELECT * FROM log_messages
        WHERE verbosity IN ('Warning', 'Error')
        ORDER BY time_seconds DESC
        LIMIT ?
        \"\"\",
        (limit,),
    )


if __name__ == "__main__":
    print(json.dumps(get_trace_summary(), indent=2))
"""


def write_generated_server(server_dir: Path, trace_name: str, metadata: dict[str, Any]) -> None:
    readme = f"""# Trace Server: {trace_name}

This generated trace server is backed by precomputed SQLite/JSON artifacts.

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
- `get_timer_hotspots`
- `get_log_warnings`
"""
    (server_dir / "README.md").write_text(readme, encoding="utf-8")
    (server_dir / "server.py").write_text(SERVER_TEMPLATE, encoding="utf-8")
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
        else:
            trace_id = server_dir.name
            trace_name = server_dir.name
            source_utrace_path = ""
            source_sha256 = None
            engine_version = None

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
                "extractor_version": "csv-bridge-v1",
                "created_at_utc": utc_now_iso(),
                "updated_at_utc": utc_now_iso(),
            }
        )

    payload = {"version": 1, "generated_at_utc": utc_now_iso(), "traces": traces}
    REGISTRY_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def build_trace_artifacts(inputs: BuildInputs) -> dict[str, Any]:
    trace_name = normalize_trace_name(inputs.trace_path)
    server_dir = inputs.generated_root / trace_name
    server_dir.mkdir(parents=True, exist_ok=True)

    threads = load_csv(inputs.export_dir / "Threads.csv")
    timers = load_csv(inputs.export_dir / "Timers.csv")
    timer_stats = load_csv(inputs.export_dir / "TimerStatistics.csv")
    log_summary = parse_log_summary(inputs.export_dir / "insights_cmd.log")

    metadata = build_metadata(trace_name, inputs.trace_path, log_summary, threads, timers, timer_stats)

    db_path = server_dir / "trace_index.sqlite"
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        ensure_schema(conn)
        hotspots = insert_rows(conn, metadata, threads, timers, timer_stats)
        metadata["top_timer_hotspots"] = hotspots[:10]
        conn.execute("DELETE FROM trace_metadata")
        conn.executemany(
            "INSERT OR REPLACE INTO trace_metadata(key, value) VALUES (?, ?)",
            [(key, json.dumps(value) if isinstance(value, (dict, list)) else str(value)) for key, value in metadata.items()],
        )
        conn.commit()
    finally:
        conn.close()

    write_generated_server(server_dir, trace_name, metadata)

    # Keep a copy of the SQLite artifact in the central index folder for easier bulk inspection.
    central_db_path = inputs.trace_indexes_root / f"{trace_name}.sqlite"
    shutil.copy2(db_path, central_db_path)

    refresh_registry(inputs.generated_root)
    return {
        "trace_name": trace_name,
        "server_dir": str(server_dir),
        "sqlite_path": str(db_path),
        "metadata_path": str(server_dir / "trace_metadata.json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build trace metadata and SQLite artifacts from official Unreal Insights CSV exports.")
    parser.add_argument("--trace", required=True, type=Path)
    parser.add_argument("--export-dir", required=True, type=Path)
    parser.add_argument("--generated-root", type=Path, default=ROOT / "GeneratedTraceServers")
    parser.add_argument("--processed-root", type=Path, default=ROOT / "ProcessedInsightFiles")
    parser.add_argument("--trace-indexes-root", type=Path, default=ROOT / "TraceIndexes")
    args = parser.parse_args()

    result = build_trace_artifacts(
        BuildInputs(
            trace_path=args.trace.resolve(),
            export_dir=args.export_dir.resolve(),
            generated_root=args.generated_root.resolve(),
            processed_root=args.processed_root.resolve(),
            trace_indexes_root=args.trace_indexes_root.resolve(),
        )
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
