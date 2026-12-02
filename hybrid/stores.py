"""SQL + Redis hybrid document store.

SQL = source-of-truth document table; Redis = NoSQL key-value mirror/cache.
No clinical fields; no PII in events/logs; no secrets; no hard-coded model.
No-PII/no-clinical runtime guards; no clinical invention; no verified.

Atomicity note: SQL `transaction.atomic` + Redis `set` + read-back + canonical
reconciliation + best-effort restore/rollback. This is NOT a two-system atomic
transaction across SQL and Redis; no transactional outbox/Kafka in this app.
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from django.db import transaction

from hybrid.models import SqlDocument
from hybrid.validation import (
    HybridStoreError,
    assert_no_pii_or_clinical,
    assert_no_pii_or_clinical_key,
    assert_no_pii_or_clinical_raw_bytes,
)

__all__ = [
    "HybridStore",
    "HybridStoreError",
    "NoSqlStore",
    "RedisDocumentStore",
    "SqlDocumentStore",
    "hybrid_store_from_settings",
]


class NoSqlStore(Protocol):
    namespace: str

    def set(self, key: str, value: bytes) -> bool: ...
    def get(self, key: str) -> bytes | None: ...
    def delete(self, key: str) -> int: ...


class SqlDocumentStore:
    def __init__(self, namespace: str = "medtriage") -> None:
        self.namespace = namespace

    def _key(self, key: str) -> str:
        assert_no_pii_or_clinical_key(key)
        return f"{self.namespace}:{key}"

    def put(self, key: str, value: dict[str, Any]) -> bool:
        """Persist JSON document. No clinical fields; no PII; no transcript."""
        assert_no_pii_or_clinical_key(key)
        assert_no_pii_or_clinical(value)
        _canonical(value)  # fail fast on non-JSON / invalid structure; no silent drop
        SqlDocument.objects.update_or_create(
            key=self._key(key),
            defaults={"namespace": self.namespace, "value": value},
        )
        return True

    def get(self, key: str) -> dict[str, Any] | None:
        obj = SqlDocument.objects.filter(key=self._key(key)).first()
        return obj.value if obj is not None else None

    def delete(self, key: str) -> int:
        deleted, _ = SqlDocument.objects.filter(key=self._key(key)).delete()
        return int(deleted)


class RedisDocumentStore:
    """Redis NoSQL document mirror. `redis_client` injectable for tests."""

    def __init__(self, redis_client: Any, namespace: str = "medtriage") -> None:
        self.redis_client = redis_client
        self.namespace = namespace

    def _key(self, key: str) -> str:
        assert_no_pii_or_clinical_key(key)
        return f"{self.namespace}:{key}"

    def set(self, key: str, value: bytes) -> bool:
        """Set raw bytes under namespaced key; surface Redis `set` result."""
        assert_no_pii_or_clinical_key(key)
        assert_no_pii_or_clinical_raw_bytes(value)
        return bool(self.redis_client.set(self._key(key), value))

    def get(self, key: str) -> bytes | None:
        return self.redis_client.get(self._key(key))

    def delete(self, key: str) -> int:
        return int(self.redis_client.delete(self._key(key)))

    def put(self, key: str, value: dict[str, Any]) -> bool:
        """Mirror JSON document; `sort_keys`; surface `set` result; no PII/clinical."""
        assert_no_pii_or_clinical_key(key)
        assert_no_pii_or_clinical(value)
        payload = _dumps(value).encode("utf-8")
        set_result = self.set(key, payload)
        if not set_result:
            raise HybridStoreError("Redis set returned false; no silent drop")
        return True

    def get_json(self, key: str) -> dict[str, Any] | None:
        raw = self.redis_client.get(self._key(key))
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HybridStoreError("read-back mismatch: invalid Redis JSON; no silent drop") from exc
        if not isinstance(parsed, dict):
            raise HybridStoreError("read-back mismatch: Redis JSON must be object; no silent drop")
        assert_no_pii_or_clinical(parsed)
        return parsed

    def delete_key(self, key: str) -> int:
        return int(self.redis_client.delete(self._key(key)))


def hybrid_store_from_settings() -> HybridStore:
    """Build SQL + Redis hybrid from Django settings. No secrets in code; no PII; no clinical fields."""
    import redis  # noqa: PLC0415
    from django.conf import settings  # noqa: PLC0415

    redis_url = getattr(settings, "REDIS_NOSQL_URL", "redis://localhost:6379/2")
    redis_client = redis.Redis.from_url(redis_url, decode_responses=False)
    namespace = getattr(settings, "HYBRID_STORE_NAMESPACE", "medtriage")
    return HybridStore(
        sql=SqlDocumentStore(namespace=namespace),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace=namespace),
    )


def _dumps(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _canonical(value: dict[str, Any] | None) -> str:
    if value is None:
        return ""
    try:
        return _dumps(value)
    except (TypeError, ValueError) as exc:
        raise HybridStoreError("no silent drop: value not canonical JSON") from exc


def _reconcile(expected: dict[str, Any], sql_value: dict[str, Any] | None, nosql_value: dict[str, Any] | None) -> None:
    """Read-back + canonical reconciliation. No silent drop."""
    expected_c = _canonical(expected)
    sql_c = _canonical(sql_value)
    nosql_c = _canonical(nosql_value)
    if sql_c != expected_c:
        raise HybridStoreError("read-back mismatch: SQL; no silent drop")
    if nosql_c != expected_c:
        raise HybridStoreError("read-back mismatch: Redis; no silent drop")
    if sql_c != nosql_c:
        raise HybridStoreError("reconciliation mismatch: SQL != Redis; no silent drop")


class HybridStore:
    """SQL + Redis hybrid. SQL source-of-truth; Redis mirror/cache.

    `put`: no-PII/no-clinical guard, `transaction.atomic`, write SQL + Redis,
    read-back, canonical reconcile, best-effort restore/rollback, raise
    `HybridStoreError`; no silent drop. NOT a two-system atomic transaction.
    `get`: Redis first, SQL fallback; read-only.
    `delete`: `transaction.atomic`, safe order, read-back verify absent,
    best-effort restore, raise `HybridStoreError`; no silent drop.
    """

    def __init__(self, sql: SqlDocumentStore, nosql: RedisDocumentStore) -> None:
        self.sql = sql
        self.nosql = nosql

    @property
    def namespace(self) -> str:
        return self.sql.namespace

    def put(self, key: str, value: dict[str, Any]) -> bool:
        assert_no_pii_or_clinical_key(key)
        assert_no_pii_or_clinical(value)
        _canonical(value)

        previous_nosql = self.nosql.get_json(key)

        with transaction.atomic():
            try:
                self.sql.put(key, value)

                set_result = self.nosql.put(key, value)
                if not set_result:
                    raise HybridStoreError("Redis set returned false; no silent drop")

                sql_readback = self.sql.get(key)
                nosql_readback = self.nosql.get_json(key)
                _reconcile(value, sql_readback, nosql_readback)
                return True
            except HybridStoreError as exc:
                self._restore_nosql(key, previous_nosql)
                raise exc
            except Exception as exc:
                self._restore_nosql(key, previous_nosql)
                raise HybridStoreError("hybrid put failed; SQL rolled back; Redis restored best-effort; no silent drop") from exc

    def get(self, key: str) -> dict[str, Any] | None:
        value = self.nosql.get_json(key)
        if value is not None:
            return value
        return self.sql.get(key)

    def delete(self, key: str) -> bool:
        assert_no_pii_or_clinical_key(key)

        previous_nosql = self.nosql.get_json(key)

        with transaction.atomic():
            try:
                # Safe order for Redis-first reads + SQL fallback + reconciliation:
                # remove Redis mirror first, then SQL source-of-truth, then verify both absent.
                # On failure: SQL atomic rollback + best-effort Redis restore + raise; no silent drop.
                self.nosql.delete_key(key)
                self.sql.delete(key)

                if self.sql.get(key) is not None:
                    raise HybridStoreError("delete read-back mismatch: SQL still present; no silent drop")
                if self.nosql.get_json(key) is not None:
                    raise HybridStoreError("delete read-back mismatch: Redis still present; no silent drop")
                return True
            except HybridStoreError as exc:
                self._restore_nosql(key, previous_nosql)
                raise exc
            except Exception as exc:
                self._restore_nosql(key, previous_nosql)
                raise HybridStoreError("hybrid delete failed; SQL rolled back; Redis restored best-effort; no silent drop") from exc

    def _restore_nosql(self, key: str, previous: dict[str, Any] | None) -> None:
        """Best-effort Redis restore. Raise on failure; no silent drop."""
        try:
            if previous is None:
                self.nosql.delete_key(key)
                if self.nosql.get_json(key) is not None:
                    raise HybridStoreError("restore failed: Redis not absent; no silent drop")
            else:
                if not self.nosql.put(key, previous):
                    raise HybridStoreError("restore failed: Redis set returned false; no silent drop")
                if _canonical(self.nosql.get_json(key)) != _canonical(previous):
                    raise HybridStoreError("restore failed: Redis read-back mismatch; no silent drop")
        except HybridStoreError:
            raise
        except Exception as exc:
            raise HybridStoreError("restore failed; no silent drop") from exc
