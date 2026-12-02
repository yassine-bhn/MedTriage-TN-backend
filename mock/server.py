"""Stdlib contract-mock HTTP server (no Flask; synthetic; no PII; no secrets; no hard-coded model).

Frozen OpenAPI contract source-of-truth; contract tests vs this mock (S0-06).
JWT: any non-empty synthetic `Authorization: Bearer <token>` accepted; 401 without. No real secret. No PII logs.
Routes match `contracts/openapi/medtriage.openapi.yaml`. No real data. proposal; not a medical device; no diagnosis.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from mock import responses

COMMANDS = responses.COMMANDS

# CQRS command → default resulting state (synthetic; no clinical content invented)
_COMMAND_STATE = {
    "SubmitCase": "INPUT_READY",
    "ConfirmTranscript": "TRIAGE_RUNNING",
    "ReuploadImaging": "NEEDS_REUPLOAD",
    "ValidateReport": "VALIDATED",  # DOCTOR_REVIEW→VALIDATED
    "RejectReport": "DOCTOR_REVIEW",
    "RetryFailed": "CREATED",  # FAILED manual retry
}


class MockServer(ThreadingHTTPServer):
    """Synthetic contract mock server."""

    daemon_threads = True
    allow_reuse_address = True


def _is_authed(headers: Any) -> bool:
    auth = headers.get("Authorization", "") if headers is not None else ""
    if not isinstance(auth, str):
        return False
    parts = auth.split(" ", 1)
    return len(parts) == 2 and parts[0].lower() == "bearer" and bool(parts[1].strip())


def _json_bytes(obj: dict[str, Any]) -> bytes:
    return json.dumps(obj).encode("utf-8")


def make_handler() -> type[BaseHTTPRequestHandler]:
    class MockHandler(BaseHTTPRequestHandler):
        # no PII logs; silence request logging entirely
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send(self, status: int, obj: dict[str, Any]) -> None:
            body = _json_bytes(obj)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _require_auth(self) -> bool:
            if _is_authed(self.headers):
                return True
            self._send(401, {"error": "unauthorized", "detail": "JWT bearer required; no PII"})
            return False

        def _read_json_body(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                length = 0
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                return {}
            return data if isinstance(data, dict) else {}

        # ---------------- queries (read-only) ----------------
        def do_GET(self) -> None:  # noqa: N802
            if not self._require_auth():
                return
            path = self.path.split("?", 1)[0].rstrip("/") or "/"
            if path == "/api/v1/models":
                self._send(200, responses.model_versions_dto())
                return
            if path == "/api/v1/doctor/queue":
                self._send(200, responses.doctor_queue_dto())
                return
            if path.startswith("/api/v1/cases/"):
                rest = path[len("/api/v1/cases/"):]
                if rest.endswith("/report"):
                    case_id = rest[: -len("/report")]
                    self._send(200, responses.report_dto(case_id))
                    return
                if rest and "/" not in rest:
                    self._send(200, responses.case_dto(rest))
                    return
            self._send(404, {"error": "not found", "detail": "no PII"})

        # ---------------- commands (mutation; CQRS) ----------------
        def do_POST(self) -> None:  # noqa: N802
            if not self._require_auth():
                return
            path = self.path.split("?", 1)[0].rstrip("/") or "/"
            prefix = "/api/v1/commands/"
            if path.startswith(prefix):
                command = path[len(prefix):]
                if command in COMMANDS:
                    body = self._read_json_body()
                    case_id = body.get("case_id") if isinstance(body.get("case_id"), str) else responses.SYNTHETIC_CASE_ID
                    idem = body.get("idempotency_key") if isinstance(body.get("idempotency_key"), str) else ""
                    state = _COMMAND_STATE.get(command, "REPORT_READY")
                    self._send(200, responses.command_result(command, case_id, idem, state=state))
                    return
                self._send(404, {"error": "unknown command", "detail": "no silent drop + DLQ needs-human"})
                return
            self._send(404, {"error": "not found", "detail": "no PII"})

    return MockHandler


def start_mock_server(host: str = "127.0.0.1", port: int = 0) -> tuple[MockServer, threading.Thread, str]:
    """Start synthetic contract mock on an ephemeral port; returns (server, thread, base_url)."""
    server = MockServer((host, port), make_handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    bound_host, bound_port = server.server_address[0], server.server_address[1]
    base_url = f"http://{bound_host}:{bound_port}"
    return server, thread, base_url
