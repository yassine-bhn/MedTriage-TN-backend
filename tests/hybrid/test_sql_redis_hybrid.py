"""TDD: SQL + Redis hybrid document store. No clinical data; no PII; no secrets."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from django.conf import settings
from django.test import override_settings

from hybrid.stores import (
    HybridStore,
    HybridStoreError,
    RedisDocumentStore,
    SqlDocumentStore,
    hybrid_store_from_settings,
)
from hybrid.models import SqlDocument


class FakeRedis:
    def __init__(self, *, set_result: bool = True) -> None:
        self.data: dict[str, bytes] = {}
        self.set_result = set_result

    def set(self, key: str, value: bytes) -> bool:
        if self.set_result:
            self.data[key] = value
        return self.set_result

    def get(self, key: str) -> bytes | None:
        return self.data.get(key)

    def delete(self, key: str) -> int:
        return 1 if self.data.pop(key, None) is not None else 0


def test_sql_redis_hybrid_store_writes_sql_and_redis_and_prefers_redis(db) -> None:
    redis_client = FakeRedis()
    sql = SqlDocumentStore()
    nosql = RedisDocumentStore(redis_client=redis_client, namespace="medtriage")
    store = HybridStore(sql=sql, nosql=nosql)

    store.put("case-0001", {"status": "CREATED", "no_pii": True})

    assert SqlDocument.objects.get(key="medtriage:case-0001").value == {"status": "CREATED", "no_pii": True}
    assert redis_client.data["medtriage:case-0001"] == b'{"no_pii":true,"status":"CREATED"}'
    assert store.get("case-0001") == {"status": "CREATED", "no_pii": True}

    # Redis NoSQL preferred, SQL fallback.
    redis_client.delete("medtriage:case-0001")
    assert store.get("case-0001") == {"status": "CREATED", "no_pii": True}

    store.delete("case-0001")
    assert store.get("case-0001") is None
    assert not SqlDocument.objects.filter(key="medtriage:case-0001").exists()


def test_redis_document_store_set_applies_namespace_and_surfaces_set_result() -> None:
    redis_client = FakeRedis()
    nosql = RedisDocumentStore(redis_client=redis_client, namespace="medtriage")

    # `set` must not bypass `_key`; `set` result must be surfaced, not swallowed.
    assert nosql.set("case-0001", b'{"status":"CREATED"}') is True
    assert redis_client.data["medtriage:case-0001"] == b'{"status":"CREATED"}'
    assert nosql.get("case-0001") == b'{"status":"CREATED"}'
    assert nosql.delete("case-0001") == 1
    assert nosql.get("case-0001") is None

    nosql.set("case-0001", b'{"status":"CREATED"}')
    assert nosql.delete("case-0001") == 1
    assert redis_client.data == {}


def test_redis_document_store_put_returns_set_result_and_json_readback(db) -> None:
    redis_client = FakeRedis()
    nosql = RedisDocumentStore(redis_client=redis_client, namespace="medtriage")

    assert nosql.put("case-0001", {"status": "CREATED", "no_pii": True}) is True
    assert redis_client.data["medtriage:case-0001"] == b'{"no_pii":true,"status":"CREATED"}'
    assert json.loads(redis_client.data["medtriage:case-0001"].decode("utf-8")) == {
        "no_pii": True,
        "status": "CREATED",
    }
    assert nosql.get_json("case-0001") == {"no_pii": True, "status": "CREATED"}


def test_redis_document_store_put_raises_when_set_returns_false() -> None:
    redis_client = FakeRedis(set_result=False)
    nosql = RedisDocumentStore(redis_client=redis_client, namespace="medtriage")

    with pytest.raises(HybridStoreError):
        nosql.put("case-0001", {"status": "CREATED", "no_pii": True})

    assert redis_client.data == {}


def test_hybrid_put_returns_success_only_after_readback_reconciliation(db) -> None:
    redis_client = FakeRedis()
    store = HybridStore(
        sql=SqlDocumentStore(),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace="medtriage"),
    )

    # `put` must not return None; success only after SQL + Redis read-back + reconciliation.
    assert store.put("case-0001", {"status": "CREATED", "no_pii": True}) is True
    assert SqlDocument.objects.get(key="medtriage:case-0001").value == {"status": "CREATED", "no_pii": True}
    assert json.loads(redis_client.data["medtriage:case-0001"].decode("utf-8")) == {
        "no_pii": True,
        "status": "CREATED",
    }
    assert store.get("case-0001") == {"status": "CREATED", "no_pii": True}


def test_hybrid_put_rolls_back_sql_and_raises_when_redis_set_returns_false(db) -> None:
    redis_client = FakeRedis(set_result=False)
    store = HybridStore(
        sql=SqlDocumentStore(),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace="medtriage"),
    )

    with pytest.raises(HybridStoreError):
        store.put("case-0001", {"status": "CREATED", "no_pii": True})

    assert not SqlDocument.objects.filter(key="medtriage:case-0001").exists()
    assert redis_client.data == {}


def test_hybrid_put_raises_on_readback_mismatch_and_rolls_back(db) -> None:
    class MismatchRedis(FakeRedis):
        def set(self, key: str, value: bytes) -> bool:
            self.data[key] = b"{}"
            return True

    redis_client = MismatchRedis()
    store = HybridStore(
        sql=SqlDocumentStore(),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace="medtriage"),
    )

    with pytest.raises(HybridStoreError):
        store.put("case-0001", {"status": "CREATED", "no_pii": True})

    assert not SqlDocument.objects.filter(key="medtriage:case-0001").exists()


def test_hybrid_put_rejects_no_pii_and_no_clinical_values_without_writing(db) -> None:
    redis_client = FakeRedis()
    store = HybridStore(
        sql=SqlDocumentStore(),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace="medtriage"),
    )

    forbidden_values = [
        {"email": "person@example.invalid"},
        {"patient_name": "not allowed"},
        {"mrn": "not allowed"},
        {"transcript": "not allowed"},
        {"raw_audio": "not allowed"},
        {"patient_image": "not allowed"},
        {"xray": "not allowed"},
        {"diagnosis": "not allowed"},
        {"symptom": "not allowed"},
        {"medicine": "not allowed"},
        {"prescription": "not allowed"},
        {"dosage": "not allowed"},
        {"clinical": {"diagnosis": "not allowed"}},
        {"nested": [{"full_name": "not allowed"}]},
        {"nested": [{"safe": {"reviewed_by": "not allowed"}}]},
    ]

    for value in forbidden_values:
        with pytest.raises(HybridStoreError):
            store.put("case-0001", value)

    assert not SqlDocument.objects.filter(key="medtriage:case-0001").exists()
    assert redis_client.data == {}


def test_hybrid_put_accepts_nonclinical_no_pii_marker_values(db) -> None:
    redis_client = FakeRedis()
    store = HybridStore(
        sql=SqlDocumentStore(),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace="medtriage"),
    )

    assert store.put("case-0001", {"status": "CREATED", "no_pii": True, "no_clinical": True}) is True
    assert store.get("case-0001") == {"status": "CREATED", "no_pii": True, "no_clinical": True}


def test_sql_document_save_rejects_no_pii_and_no_clinical_values(db) -> None:
    with pytest.raises(HybridStoreError):
        SqlDocument.objects.create(key="medtriage:bad", value={"email": "person@example.invalid"})
    with pytest.raises(HybridStoreError):
        SqlDocument.objects.create(key="medtriage:bad", value={"diagnosis": "not allowed"})

    assert SqlDocument.objects.count() == 0


def test_hybrid_delete_safe_order_readback_and_returns_success(db) -> None:
    redis_client = FakeRedis()
    store = HybridStore(
        sql=SqlDocumentStore(),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace="medtriage"),
    )

    store.put("case-0001", {"status": "CREATED", "no_pii": True})

    # `delete` returns success only after SQL + Redis read-back verifies absence.
    assert store.delete("case-0001") is True
    assert store.get("case-0001") is None
    assert not SqlDocument.objects.filter(key="medtriage:case-0001").exists()
    assert redis_client.data == {}


def test_hybrid_delete_raises_when_redis_delete_does_not_remove_mirror(db) -> None:
    class FailingDeleteRedis(FakeRedis):
        def delete(self, key: str) -> int:
            return 0  # do not pop; simulate failed Redis deletion

    redis_client = FailingDeleteRedis()
    store = HybridStore(
        sql=SqlDocumentStore(),
        nosql=RedisDocumentStore(redis_client=redis_client, namespace="medtriage"),
    )

    store.put("case-0001", {"status": "CREATED", "no_pii": True})

    with pytest.raises(HybridStoreError):
        store.delete("case-0001")


def test_hybrid_store_from_settings_uses_redis_nosql_url_and_namespace() -> None:
    redis_client = FakeRedis()
    with (
        patch("redis.Redis.from_url", return_value=redis_client) as mock_from_url,
        override_settings(REDIS_NOSQL_URL="redis://example.invalid:6379/2", HYBRID_STORE_NAMESPACE="medtriage-test"),
    ):
        store = hybrid_store_from_settings()

    mock_from_url.assert_called_once_with("redis://example.invalid:6379/2", decode_responses=False)
    assert store.namespace == "medtriage-test"
    assert store.nosql.namespace == "medtriage-test"
    assert store.nosql.redis_client is redis_client


def test_django_cache_uses_redis_and_celery_uses_redis() -> None:
    assert settings.CACHES["default"]["BACKEND"] == "django.core.cache.backends.redis.RedisCache"
    assert settings.CACHES["default"]["LOCATION"]

    from medtriage.celery import app  # noqa: PLC0415

    assert app.conf.broker_url
    assert app.conf.result_backend
    assert app.conf.broker_url.startswith("redis://") or app.conf.broker_url.startswith("rediss://")
