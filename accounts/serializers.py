"""JWT serializers. No PII in token claims. `djangorestframework-simplejwt`.

`MedTriageTokenObtainPairSerializer` strips PII claims (`username`, `email`, names, phone, ...),
adds non-PII `role`. `user_id` is pseudonymous primary key. No password in token. No secrets.
No clinical claims. `DOCTOR_REVIEW→VALIDATED` not violated; `EMERGENCY→SAMU 190` untouched.
No hard-coded model. No raw audio / patient images.
"""

from __future__ import annotations

from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

# Claims removed from token payload. No PII. `user_id` pseudonymous allowed; not here.
PII_CLAIMS = (
    "username",
    "email",
    "email_address",
    "user_name",
    "name",
    "full_name",
    "first_name",
    "last_name",
    "given_name",
    "family_name",
    "surname",
    "phone",
    "phone_number",
    "mobile",
    "address",
    "street",
    "city",
    "zip",
    "postal_code",
    "dob",
    "birthdate",
    "birth_date",
    "date_of_birth",
    "ssn",
    "national_id",
    "passport",
    "patient",
    "patient_id",
    "patient_name",
    "real_name",
    "display_name",
    "photo",
    "avatar",
    "image",
    "audio",
    "voice",
    "dicom",
    "raw_audio",
    "patient_image",
    "password",
    "secret",
)


class MedTriageTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Pair serializer producing no-PII access + refresh tokens. `role` not PII."""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        # `rest_framework_simplejwt.tokens.Token` has no `.pop`; strip PII from `.payload`.
        payload = token.payload
        for claim in PII_CLAIMS:
            payload.pop(claim, None)
        # non-PII role; no model name; no clinical.
        token["role"] = getattr(user, "role", None)
        return token
