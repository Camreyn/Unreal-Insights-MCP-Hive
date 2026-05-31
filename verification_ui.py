from __future__ import annotations

import importlib.util
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from server import MCPHive


ROOT = Path(__file__).resolve().parent
UI_ROOT = ROOT / "ui" / "verification"


class VerificationApp:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = root
        self.hive = MCPHive(root)

    def _trace_entry(self, trace_id: str) -> dict:
        trace = self.hive.get_trace_server_metadata(trace_id)
        if not trace:
            raise KeyError(f"Unknown trace id: {trace_id}")
        return trace

    def _load_trace_module(self, trace_id: str):
        trace = self._trace_entry(trace_id)
        server_path = Path(trace["server_dir"]) / "server.py"
        module_name = f"trace_server_{trace_id}"
        spec = importlib.util.spec_from_file_location(module_name, server_path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Unable to load generated server: {server_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def list_traces(self) -> dict:
        return {
            "status": "ok",
            "traces": self.hive.list_trace_servers(),
        }

    def trace_overview(self, trace_id: str) -> dict:
        module = self._load_trace_module(trace_id)
        summary = module.get_trace_summary()
        return {
            "status": "ok",
            "trace_id": trace_id,
            "summary": summary,
            "slowest_frames": module.get_slowest_frames(limit=10),
            "hotspots": module.get_timer_hotspots(limit=15),
            "warnings": module.get_log_warnings(limit=20),
            "spike": module.explain_spike(),
        }

    def trace_search(self, trace_id: str, query: str) -> dict:
        module = self._load_trace_module(trace_id)
        return {
            "status": "ok",
            "trace_id": trace_id,
            "query": query,
            "results": module.search_events(query, limit=20),
        }

    def trace_frame(self, trace_id: str, frame_index: int) -> dict:
        module = self._load_trace_module(trace_id)
        return {
            "status": "ok",
            "trace_id": trace_id,
            "frame_index": frame_index,
            "frame": module.compare_frames(frame_index, frame_index),
            "events": module.list_frame_events(frame_index, limit=50),
        }

    def compare_traces(self, left: str, right: str) -> dict:
        return self.hive.compare_traces(left, right)

    def search_all(self, query: str) -> dict:
        return self.hive.search_all_traces(query, limit_per_trace=10)


APP = VerificationApp()


class VerificationRequestHandler(BaseHTTPRequestHandler):
    server_version = "MCPHiveVerificationUI/0.1"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        try:
            if path == "/":
                return self._serve_file("index.html", "text/html; charset=utf-8")
            if path == "/app.css":
                return self._serve_file("app.css", "text/css; charset=utf-8")
            if path == "/app.js":
                return self._serve_file("app.js", "application/javascript; charset=utf-8")
            if path == "/api/traces":
                return self._send_json(APP.list_traces())
            if path.startswith("/api/traces/") and path.endswith("/overview"):
                trace_id = path.split("/")[3]
                return self._send_json(APP.trace_overview(trace_id))
            if path.startswith("/api/traces/") and path.endswith("/search"):
                trace_id = path.split("/")[3]
                search_query = (query.get("q") or [""])[0]
                return self._send_json(APP.trace_search(trace_id, search_query))
            if path.startswith("/api/traces/") and "/frames/" in path:
                parts = path.split("/")
                trace_id = parts[3]
                frame_index = int(parts[5])
                return self._send_json(APP.trace_frame(trace_id, frame_index))
            if path == "/api/compare":
                left = (query.get("left") or [""])[0]
                right = (query.get("right") or [""])[0]
                return self._send_json(APP.compare_traces(left, right))
            if path == "/api/search-all":
                search_query = (query.get("q") or [""])[0]
                return self._send_json(APP.search_all(search_query))
        except KeyError as exc:
            return self._send_json({"status": "error", "message": str(exc)}, status=HTTPStatus.NOT_FOUND)
        except Exception as exc:  # noqa: BLE001
            return self._send_json({"status": "error", "message": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        self._send_json({"status": "error", "message": f"Unknown route: {path}"}, status=HTTPStatus.NOT_FOUND)

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def _serve_file(self, relative_path: str, content_type: str) -> None:
        file_path = UI_ROOT / relative_path
        if not file_path.exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    host = "127.0.0.1"
    port = 8765
    httpd = ThreadingHTTPServer((host, port), VerificationRequestHandler)
    print(json.dumps({"status": "ok", "url": f"http://{host}:{port}"}, indent=2))
    httpd.serve_forever()


if __name__ == "__main__":
    main()
