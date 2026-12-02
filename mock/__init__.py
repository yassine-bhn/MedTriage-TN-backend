"""Contract mock server (S0-06) — synthetic only; no real data; no PII; no secrets; no hard-coded model.

proposal; not a medical device; no diagnosis; `01-decisions.md` wins. Frozen OpenAPI contract source-of-truth
(`contracts/openapi/medtriage.openapi.yaml`); contract tests vs this mock. Stdlib `http.server`; not Flask.
JWT: any non-empty synthetic Bearer token accepted in the mock; 401 without. No real auth secret. No PII logs.
"""

from __future__ import annotations

from mock.server import MockServer, start_mock_server

__all__ = ["MockServer", "start_mock_server"]
