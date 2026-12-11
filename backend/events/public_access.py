"""Short-lived, event-scoped grants for anonymous public gallery visitors."""

import secrets
from hmac import compare_digest

from django.conf import settings
from django.core import signing
from django.core.signing import BadSignature, SignatureExpired
from rest_framework.exceptions import PermissionDenied


GALLERY_ACCESS_SALT = "fotozin.public-gallery.access.v1"


def issue_gallery_access(event, password_verified=False):
    payload = {
        "event_id": str(event.pk),
        "public_token": event.public_token,
        "session_id": secrets.token_urlsafe(24),
        "password_verified": bool(password_verified),
    }
    return signing.dumps(payload, salt=GALLERY_ACCESS_SALT)


def validate_gallery_access(event, raw_token):
    if not raw_token:
        return None
    try:
        payload = signing.loads(
            raw_token,
            salt=GALLERY_ACCESS_SALT,
            max_age=settings.PUBLIC_GALLERY_ACCESS_TOKEN_MAX_AGE,
        )
    except (BadSignature, SignatureExpired):
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("event_id") != str(event.pk)
        or not compare_digest(
            str(payload.get("public_token", "")),
            event.public_token,
        )
        or not payload.get("session_id")
    ):
        return None
    if (
        event.settings.access_type == "password_protected"
        and payload.get("password_verified") is not True
    ):
        return None
    return payload


def gallery_access_from_request(request, event):
    raw_token = (
        request.headers.get("X-Gallery-Access", "")
        or request.query_params.get("access", "")
    )
    payload = validate_gallery_access(event, raw_token)
    if payload is None:
        raise PermissionDenied(
            "Gallery access is missing or expired. Reopen the gallery link."
        )
    return payload, raw_token
