"""SQL side of SQL + Redis hybrid. JSON documents; no clinical fields; no PII in events/logs."""

from __future__ import annotations

from django.db import models

from hybrid.validation import assert_no_pii_or_clinical, assert_no_pii_or_clinical_key


class SqlDocument(models.Model):
    key = models.CharField(max_length=255, unique=True)
    namespace = models.CharField(max_length=128, default="medtriage")
    value = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]

    def save(self, *args, **kwargs) -> None:
        # no-PII/no-clinical runtime guard; no clinical fields; no transcript; no raw audio/image; no PII.
        assert_no_pii_or_clinical_key(self.key)
        assert_no_pii_or_clinical_key(self.namespace)
        assert_no_pii_or_clinical(self.value)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.key
