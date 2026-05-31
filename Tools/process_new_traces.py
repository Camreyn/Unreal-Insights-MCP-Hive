from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
INCOMING_ROOT = ROOT / "IncomingInsightFiles"
PROCESSED_ROOT = ROOT / "ProcessedInsightFiles"
GENERATED_ROOT = ROOT / "GeneratedTraceServers"
TRACE_INDEXES_ROOT = ROOT / "TraceIndexes"
DEFAULT_ENGINE_ROOT = Path(r"C:\UE5_Engine\UE_5.7\Engine")
COMMANDLET_RUNNER = ROOT / "Tools" / "MCPHiveTraceHost" / "run_trace_extract_commandlet.ps1"
ARTIFACT_BUILDER = ROOT / "Tools" / "build_trace_artifacts_from_summary.py"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ProcessResult:
    trace_name: str
    source_path: str
    status: str
    output_dir: str | None = None
    generated_server_dir: str | None = None
    processed_path: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_name": self.trace_name,
            "source_path": self.source_path,
            "status": self.status,
            "output_dir": self.output_dir,
            "generated_server_dir": self.generated_server_dir,
            "processed_path": self.processed_path,
            "error": self.error,
        }


def ensure_roots() -> None:
    for root in (INCOMING_ROOT, PROCESSED_ROOT, GENERATED_ROOT, TRACE_INDEXES_ROOT):
        root.mkdir(parents=True, exist_ok=True)


def is_stable_trace(path: Path, minimum_age_seconds: int) -> bool:
    age_seconds = datetime.now(timezone.utc).timestamp() - path.stat().st_mtime
    return age_seconds >= minimum_age_seconds


def commandlet_output_dir(trace_path: Path) -> Path:
    return ROOT / "out" / f"commandlet-{trace_path.stem}"


def processed_trace_path(trace_path: Path) -> Path:
    return PROCESSED_ROOT / trace_path.name


def next_available_path(path: Path) -> Path:
    if not path.exists():
        return path

    counter = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def run_command(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=True, capture_output=True, text=True)


def run_trace_extract(trace_path: Path, engine_root: Path, metadata_only: bool) -> Path:
    out_dir = commandlet_output_dir(trace_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    command = [
        "powershell",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(COMMANDLET_RUNNER),
        "-TracePath",
        str(trace_path),
        "-OutputDir",
        str(out_dir),
        "-EngineRoot",
        str(engine_root),
    ]
    if metadata_only:
        command.append("-MetadataOnly")
    run_command(command)
    return out_dir


def build_generated_server(trace_path: Path, out_dir: Path) -> Path:
    metadata_path = out_dir / "trace_metadata.json"
    summary_path = out_dir / "trace_summary.json"
    command = [
        "python",
        str(ARTIFACT_BUILDER),
        "--trace",
        str(trace_path),
        "--summary",
        str(summary_path),
        "--generated-root",
        str(GENERATED_ROOT),
        "--trace-indexes-root",
        str(TRACE_INDEXES_ROOT),
    ]
    if metadata_path.exists():
        command.extend(["--metadata", str(metadata_path)])
    run_command(command)
    return GENERATED_ROOT / trace_path.stem


def process_trace(trace_path: Path, engine_root: Path, metadata_only: bool) -> ProcessResult:
    try:
        out_dir = run_trace_extract(trace_path, engine_root=engine_root, metadata_only=metadata_only)
        server_dir = build_generated_server(trace_path, out_dir)
        final_trace_path = next_available_path(processed_trace_path(trace_path))
        shutil.move(str(trace_path), str(final_trace_path))
        return ProcessResult(
            trace_name=trace_path.stem,
            source_path=str(trace_path),
            status="processed",
            output_dir=str(out_dir),
            generated_server_dir=str(server_dir),
            processed_path=str(final_trace_path),
        )
    except subprocess.CalledProcessError as exc:
        details = exc.stderr.strip() or exc.stdout.strip() or str(exc)
        return ProcessResult(
            trace_name=trace_path.stem,
            source_path=str(trace_path),
            status="error",
            error=details,
        )
    except Exception as exc:  # pragma: no cover - defensive path
        return ProcessResult(
            trace_name=trace_path.stem,
            source_path=str(trace_path),
            status="error",
            error=str(exc),
        )


def process_all(engine_root: Path, minimum_age_seconds: int, metadata_only: bool) -> dict[str, Any]:
    ensure_roots()
    candidates = sorted(
        path for path in INCOMING_ROOT.glob("*.utrace")
        if path.is_file() and is_stable_trace(path, minimum_age_seconds)
    )
    results = [process_trace(path, engine_root=engine_root, metadata_only=metadata_only).to_dict() for path in candidates]
    return {
        "status": "ok",
        "processed_count": len([result for result in results if result["status"] == "processed"]),
        "error_count": len([result for result in results if result["status"] == "error"]),
        "incoming_count": len(candidates),
        "generated_at_utc": utc_now_iso(),
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Process new .utrace files from IncomingInsightFiles via the TraceExtract commandlet.")
    parser.add_argument("--engine-root", type=Path, default=DEFAULT_ENGINE_ROOT)
    parser.add_argument("--minimum-age-seconds", type=int, default=5)
    parser.add_argument("--metadata-only", action="store_true")
    args = parser.parse_args()

    result = process_all(
        engine_root=args.engine_root.resolve(),
        minimum_age_seconds=args.minimum_age_seconds,
        metadata_only=args.metadata_only,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
