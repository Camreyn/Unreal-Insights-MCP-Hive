from __future__ import annotations

import json
import sqlite3
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
REGISTRY_PATH = ROOT / "TraceRegistry" / "registry.json"
PROCESS_TRACES_SCRIPT = ROOT / "Tools" / "process_new_traces.py"


@dataclass
class TraceRegistry:
    path: Path

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "generated_at_utc": None, "traces": []}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def save(self, payload: dict[str, Any]) -> None:
        payload["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


class MCPHive:
    """
    Minimal registry-backed scaffold for the future MCP aggregator.

    This is intentionally lightweight for now:
    - it does not yet speak the MCP wire protocol,
    - it centralizes the registry contract,
    - it provides callable methods matching planned aggregator tools.
    """

    def __init__(self, root: Path = ROOT) -> None:
        self.root = root
        self.registry = TraceRegistry(REGISTRY_PATH)

    @staticmethod
    def _event_signature(events: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
        signature: list[dict[str, Any]] = []
        for event in events[:limit]:
            signature.append(
                {
                    "thread_name": event.get("thread_name"),
                    "timer_name": event.get("timer_name"),
                    "duration": event.get("duration"),
                    "depth": event.get("depth"),
                }
            )
        return signature

    @staticmethod
    def _summarize_events(events: list[dict[str, Any]], limit: int = 5) -> dict[str, list[dict[str, Any]]]:
        by_timer: dict[str, dict[str, Any]] = {}
        by_thread: dict[str, dict[str, Any]] = {}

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

        def top_rows(buckets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
            return sorted(
                buckets.values(),
                key=lambda row: (row["total_duration"], row["max_duration"], row["event_count"]),
                reverse=True,
            )[:limit]

        return {
            "dominant_timers": top_rows(by_timer),
            "dominant_threads": top_rows(by_thread),
        }

    def list_trace_servers(self) -> list[dict[str, Any]]:
        data = self.registry.load()
        return data.get("traces", [])

    def get_trace_server_metadata(self, trace_id: str) -> dict[str, Any] | None:
        for trace in self.list_trace_servers():
            if trace.get("trace_id") == trace_id:
                return trace
        return None

    def refresh_trace_registry(self) -> dict[str, Any]:
        generated_root = self.root / "GeneratedTraceServers"
        traces: list[dict[str, Any]] = []

        for server_dir in sorted(p for p in generated_root.iterdir() if p.is_dir()):
            metadata_path = server_dir / "trace_metadata.json"
            index_path = server_dir / "trace_index.sqlite"
            readme_path = server_dir / "README.md"

            trace_id = server_dir.name
            trace_name = trace_id
            status = "ready" if metadata_path.exists() and index_path.exists() else "discovered"

            if metadata_path.exists():
                try:
                    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                    trace_id = metadata.get("trace_id", trace_id)
                    trace_name = metadata.get("trace_name", trace_name)
                    source_utrace_path = metadata.get("source_utrace_path", "")
                    source_sha256 = metadata.get("source_sha256")
                    engine_version = metadata.get("engine_version")
                    extractor_version = metadata.get("extractor_version")
                    game_frame_count = metadata.get("game_frame_count")
                    render_frame_count = metadata.get("render_frame_count")
                    timer_count_exported = metadata.get("timer_count_exported")
                    timing_event_count = metadata.get("timing_event_count", metadata.get("cpu_scope_count"))
                    timing_event_frame_coverage = metadata.get("timing_event_frame_coverage")
                    timing_event_frame_limit = metadata.get("timing_event_frame_limit")
                    warning_count = metadata.get("warning_count")
                except json.JSONDecodeError:
                    status = "error"
                    source_utrace_path = ""
                    source_sha256 = None
                    engine_version = None
                    extractor_version = None
                    game_frame_count = None
                    render_frame_count = None
                    timer_count_exported = None
                    timing_event_count = None
                    timing_event_frame_coverage = None
                    timing_event_frame_limit = None
                    warning_count = None
            else:
                source_utrace_path = ""
                source_sha256 = None
                engine_version = None
                extractor_version = None
                game_frame_count = None
                render_frame_count = None
                timer_count_exported = None
                timing_event_count = None
                timing_event_frame_coverage = None
                timing_event_frame_limit = None
                warning_count = None

            traces.append(
                {
                    "trace_id": trace_id,
                    "trace_name": trace_name,
                    "source_utrace_path": source_utrace_path,
                    "source_sha256": source_sha256,
                    "status": status,
                    "server_dir": str(server_dir),
                    "metadata_path": str(metadata_path),
                    "index_path": str(index_path),
                    "readme_path": str(readme_path),
                    "engine_version": engine_version,
                    "extractor_version": extractor_version,
                    "game_frame_count": game_frame_count,
                    "render_frame_count": render_frame_count,
                    "timer_count_exported": timer_count_exported,
                    "timing_event_count": timing_event_count,
                    "timing_event_frame_coverage": timing_event_frame_coverage,
                    "timing_event_frame_limit": timing_event_frame_limit,
                    "warning_count": warning_count,
                    "created_at_utc": datetime.now(timezone.utc).isoformat(),
                }
            )

        payload = {"version": 1, "generated_at_utc": None, "traces": traces}
        self.registry.save(payload)
        return payload

    def process_new_traces(self) -> dict[str, Any]:
        if not PROCESS_TRACES_SCRIPT.exists():
            return {
                "status": "error",
                "message": f"Missing processing script: {PROCESS_TRACES_SCRIPT}",
            }

        completed = subprocess.run(
            ["python", str(PROCESS_TRACES_SCRIPT)],
            capture_output=True,
            text=True,
            cwd=str(self.root),
        )
        if completed.returncode != 0:
            return {
                "status": "error",
                "returncode": completed.returncode,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
            }

        self.refresh_trace_registry()
        return json.loads(completed.stdout)

    def _load_trace_metadata_file(self, trace: dict[str, Any]) -> dict[str, Any] | None:
        metadata_path = Path(trace.get("metadata_path", ""))
        if not metadata_path.exists():
            return None
        try:
            return json.loads(metadata_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None

    def _query_trace_index(self, trace: dict[str, Any], sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        index_path = Path(trace.get("index_path", ""))
        if not index_path.exists():
            return []

        conn = sqlite3.connect(index_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def search_all_traces(self, query: str, limit_per_trace: int = 5) -> dict[str, Any]:
        query_lower = query.lower()
        like = f"%{query}%"
        matches: list[dict[str, Any]] = []
        for trace in self.list_trace_servers():
            metadata = self._load_trace_metadata_file(trace)
            if metadata is None:
                continue

            searchable = json.dumps(metadata).lower()
            timer_matches = self._query_trace_index(
                trace,
                """
                SELECT timer_id, name, total_inclusive_time, instance_count, max_inclusive_time
                FROM timer_stats_view
                WHERE name LIKE ?
                ORDER BY total_inclusive_time DESC
                LIMIT ?
                """,
                (like, limit_per_trace),
            )
            log_matches = self._query_trace_index(
                trace,
                """
                SELECT message_index, time_seconds, category, verbosity, message
                FROM log_messages
                WHERE message LIKE ? OR category LIKE ?
                ORDER BY time_seconds DESC
                LIMIT ?
                """,
                (like, like, limit_per_trace),
            )
            thread_matches = self._query_trace_index(
                trace,
                """
                SELECT thread_id, name, group_name
                FROM threads
                WHERE name LIKE ? OR group_name LIKE ?
                ORDER BY name
                LIMIT ?
                """,
                (like, like, limit_per_trace),
            )
            timing_event_matches = self._query_trace_index(
                trace,
                """
                SELECT *
                FROM timing_events_view
                WHERE timer_name LIKE ? OR thread_name LIKE ?
                ORDER BY duration DESC, start_time ASC
                LIMIT ?
                """,
                (like, like, limit_per_trace),
            )

            if query_lower in searchable or timer_matches or log_matches or thread_matches or timing_event_matches:
                matches.append(
                    {
                        "trace_id": trace.get("trace_id"),
                        "trace_name": trace.get("trace_name"),
                        "metadata_path": trace.get("metadata_path"),
                        "metadata_match": query_lower in searchable,
                        "timer_matches": timer_matches,
                        "log_matches": log_matches,
                        "thread_matches": thread_matches,
                        "timing_event_matches": timing_event_matches,
                    }
                )
        return {
            "status": "ok",
            "query": query,
            "match_count": len(matches),
            "matches": matches,
        }

    def compare_traces(self, left_trace_id: str, right_trace_id: str) -> dict[str, Any]:
        left = self.get_trace_server_metadata(left_trace_id)
        right = self.get_trace_server_metadata(right_trace_id)
        if not left or not right:
            return {
                "status": "error",
                "message": "One or both traces were not found in the registry.",
                "left_trace_id": left_trace_id,
                "right_trace_id": right_trace_id,
            }

        def load_metadata(entry: dict[str, Any]) -> dict[str, Any]:
            return json.loads(Path(entry["metadata_path"]).read_text(encoding="utf-8"))

        left_metadata = load_metadata(left)
        right_metadata = load_metadata(right)
        numeric_keys = (
            "trace_duration_seconds",
            "cpu_thread_count",
            "gpu_queue_count",
            "timer_count_exported",
            "game_frame_count",
            "render_frame_count",
        )
        comparison = []
        for key in numeric_keys:
            left_value = left_metadata.get(key)
            right_value = right_metadata.get(key)
            delta = None
            if isinstance(left_value, (int, float)) and isinstance(right_value, (int, float)):
                delta = right_value - left_value
            comparison.append(
                {
                    "key": key,
                    "left": left_value,
                    "right": right_value,
                    "delta": delta,
                }
            )

        def top_timers(entry: dict[str, Any], limit: int = 5) -> list[dict[str, Any]]:
            return self._query_trace_index(
                entry,
                """
                SELECT timer_id, name, total_inclusive_time, instance_count, max_inclusive_time
                FROM timer_stats_view
                ORDER BY total_inclusive_time DESC
                LIMIT ?
                """,
                (limit,),
            )

        def slowest_frames(entry: dict[str, Any], frame_type: str, limit: int = 5) -> list[dict[str, Any]]:
            return self._query_trace_index(
                entry,
                """
                SELECT frame_type, frame_index, start_time, end_time, duration
                FROM frames
                WHERE frame_type = ?
                ORDER BY duration DESC, frame_index ASC
                LIMIT ?
                """,
                (frame_type, limit),
            )

        def top_frame_events(entry: dict[str, Any], frame_index: int | None, limit: int = 10) -> list[dict[str, Any]]:
            if frame_index is None:
                return []
            return self._query_trace_index(
                entry,
                """
                SELECT *
                FROM timing_events_view
                WHERE frame_index = ?
                ORDER BY duration DESC, depth ASC
                LIMIT ?
                """,
                (frame_index, limit),
            )

        left_hotspots = top_timers(left)
        right_hotspots = top_timers(right)
        left_hotspot_by_name = {row.get("name"): row for row in left_hotspots if row.get("name")}
        right_hotspot_by_name = {row.get("name"): row for row in right_hotspots if row.get("name")}
        shared_hotspots = []
        for timer_name in sorted(set(left_hotspot_by_name) & set(right_hotspot_by_name)):
            left_row = left_hotspot_by_name[timer_name]
            right_row = right_hotspot_by_name[timer_name]
            left_total = left_row.get("total_inclusive_time")
            right_total = right_row.get("total_inclusive_time")
            shared_hotspots.append(
                {
                    "name": timer_name,
                    "left_total_inclusive_time": left_total,
                    "right_total_inclusive_time": right_total,
                    "delta_total_inclusive_time": (
                        right_total - left_total
                        if isinstance(left_total, (int, float)) and isinstance(right_total, (int, float))
                        else None
                    ),
                }
            )

        left_slowest_game = slowest_frames(left, "game", limit=3)
        right_slowest_game = slowest_frames(right, "game", limit=3)
        left_top_frame_events = top_frame_events(left, left_slowest_game[0]["frame_index"] if left_slowest_game else None)
        right_top_frame_events = top_frame_events(right, right_slowest_game[0]["frame_index"] if right_slowest_game else None)

        return {
            "status": "ok",
            "left_trace_id": left_trace_id,
            "right_trace_id": right_trace_id,
            "comparison": comparison,
            "top_hotspots": {
                "left": left_hotspots,
                "right": right_hotspots,
                "shared_by_name": shared_hotspots,
            },
            "slowest_game_frames": {
                "left": left_slowest_game,
                "right": right_slowest_game,
            },
            "slowest_game_frame_events": {
                "left": left_top_frame_events,
                "right": right_top_frame_events,
            },
            "slowest_game_frame_event_signature": {
                "left": self._event_signature(left_top_frame_events),
                "right": self._event_signature(right_top_frame_events),
            },
            "slowest_game_frame_event_summary": {
                "left": self._summarize_events(left_top_frame_events),
                "right": self._summarize_events(right_top_frame_events),
            },
        }


def main() -> None:
    hive = MCPHive()
    snapshot = {
        "trace_count": len(hive.list_trace_servers()),
        "registry_path": str(REGISTRY_PATH),
        "available_methods": [
            "list_trace_servers",
            "get_trace_server_metadata",
            "refresh_trace_registry",
            "process_new_traces",
            "search_all_traces",
            "compare_traces",
        ],
    }
    print(json.dumps(snapshot, indent=2))


if __name__ == "__main__":
    main()
