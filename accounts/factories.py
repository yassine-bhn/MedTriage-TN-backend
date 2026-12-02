"""factory_boy `UserFactory`. Synthetic pseudonymous usernames; no real PII; no secrets.

`proposal`; not a medical device; no diagnosis; no clinical; no real patient data.
Password synthetic test-only; not a committed secret.
"""

from __future__ import annotations

import factory
from factory.django import DjangoModelFactory

from accounts.models import User
from accounts.roles import ROLE_PATIENT

# synthetic test-only password; NOT a real secret; no PII.
SYNTHETIC_PASSWORD = "test-only-not-a-real-secret"


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User
        django_get_or_create = ("username",)
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f"synthetic-{n}")  # pseudonymous; not real PII
    role = ROLE_PATIENT
    is_active = True
    is_staff = False
    is_superuser = False

    @factory.post_generation
    def password(self, create, extracted, **kwargs):
        if not create:
            return
        self.set_password(extracted or SYNTHETIC_PASSWORD)
        self.save(update_fields=["password"])
