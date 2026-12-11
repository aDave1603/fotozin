"""Live usage reconciliation and transaction-safe subscription limit checks."""

from django.db import connection
from django.db.models import Count, F, Q, Sum

from accounts.models import PhotographerStudio, StudioMemberRole
from events.models import Event, EventStatus
from galleries.models import MediaType, Photo
from subscriptions.models import AIProcessingUsageRecord, SubscriptionStatus


GIBIBYTE = 1024**3


class SubscriptionLimitExceeded(Exception):
    """A requested operation would exceed the studio's configured plan limits."""


def acquire_studio_quota_lock(studio_id):
    """Serialize writes on both PostgreSQL and SQLite before reading usage."""
    if not connection.in_atomic_block:
        raise RuntimeError("Quota locks must be acquired inside transaction.atomic().")
    studio = PhotographerStudio.objects.select_for_update().get(pk=studio_id)
    PhotographerStudio.objects.filter(pk=studio_id).update(
        storage_used_bytes=F("storage_used_bytes")
    )
    studio.refresh_from_db()
    return studio


def _stored_file_size(file_field):
    if not file_field or not file_field.name:
        return 0
    storage = file_field.storage
    if not storage.exists(file_field.name):
        return 0
    return storage.size(file_field.name)


def actual_media_storage_bytes(studio):
    """Count original media and event covers by stored bytes, excluding archived media."""
    total = 0
    for photo in Photo.objects.filter(
        studio=studio,
        is_deleted=False,
    ).only("image_file", "thumbnail_file"):
        total += _stored_file_size(photo.image_file)
        total += _stored_file_size(photo.thumbnail_file)
    for event in Event.objects.filter(studio=studio).exclude(
        cover_image=""
    ).only("cover_image"):
        total += _stored_file_size(event.cover_image)
    return total


def _active_photographer_count(studio):
    return studio.memberships.filter(
        is_active=True,
        user__is_active=True,
        member_role__in=[
            StudioMemberRole.OWNER,
            StudioMemberRole.PHOTOGRAPHER,
        ],
    ).count()


def usage_snapshot(studio, subscription=None):
    if subscription is None:
        from subscriptions.services import (
            get_current_subscription,
            get_latest_subscription,
        )

        subscription = get_current_subscription(studio) or get_latest_subscription(studio)

    media = Photo.objects.filter(studio=studio, is_deleted=False)
    events = Event.objects.filter(studio=studio)
    event_counts = events.aggregate(
        total=Count("id"),
        active=Count("id", filter=~Q(status=EventStatus.ARCHIVED)),
    )
    media_counts = media.aggregate(
        photos=Count("id", filter=Q(media_type=MediaType.IMAGE)),
        videos=Count("id", filter=Q(media_type=MediaType.VIDEO)),
    )
    media_bytes = actual_media_storage_bytes(studio)

    ai_records = AIProcessingUsageRecord.objects.none()
    if subscription:
        ai_records = AIProcessingUsageRecord.objects.filter(
            studio_subscription=subscription,
            studio=studio,
        )
    ai_usage = ai_records.aggregate(
        photos=Count("photo_id", distinct=True),
        faces=Sum("faces_processed"),
    )
    plan = subscription.plan if subscription else None
    photographer_count = _active_photographer_count(studio)

    return {
        "subscription": subscription,
        "plan": plan,
        "events_created": event_counts["total"] or 0,
        "active_events": event_counts["active"] or 0,
        "storage_used_bytes": media_bytes,
        "photos_uploaded": media_counts["photos"] or 0,
        "videos_uploaded": media_counts["videos"] or 0,
        "ai_photos_processed": ai_usage["photos"] or 0,
        "ai_faces_processed": ai_usage["faces"] or 0,
        "active_photographers": photographer_count,
        "limits": {
            "max_events": plan.max_events if plan else None,
            "storage_limit_bytes": (
                plan.storage_limit_gb * GIBIBYTE
                if plan and plan.storage_limit_gb is not None
                else None
            ),
            "max_photos": plan.max_photos if plan else None,
            "ai_face_processing_limit": (
                plan.ai_face_processing_limit if plan else None
            ),
            "max_photographers": plan.max_photographers if plan else None,
        },
        "remaining": {
            "events": _remaining(
                plan.max_events if plan else None,
                event_counts["active"] or 0,
            ),
            "storage_bytes": _remaining(
                plan.storage_limit_gb * GIBIBYTE
                if plan and plan.storage_limit_gb is not None
                else None,
                media_bytes,
            ),
            "photos": _remaining(
                plan.max_photos if plan else None,
                media_counts["photos"] or 0,
            ),
            "ai_photos": _remaining(
                plan.ai_face_processing_limit if plan else None,
                ai_usage["photos"] or 0,
            ),
            "photographers": _remaining(
                plan.max_photographers if plan else None,
                photographer_count,
            ),
        },
    }


def _remaining(limit, used):
    return max(limit - used, 0) if limit is not None else None


def _require_writable_subscription(studio):
    from subscriptions.services import get_current_subscription

    subscription = get_current_subscription(studio)
    if not subscription or subscription.status not in (
        SubscriptionStatus.ACTIVE,
        SubscriptionStatus.TRIALING,
    ):
        raise SubscriptionLimitExceeded(
            "This studio needs an active or trialing subscription to perform this operation. "
            "Past-due, cancelled, and expired subscriptions are read-only."
        )
    return subscription


def _ensure_within_limit(label, used, requested, limit, unit):
    if limit is not None and used + requested > limit:
        available = max(limit - used, 0)
        if unit == "bytes":
            available_label = f"{available / (1024**2):.2f} MB"
        else:
            available_label = f"{available} {unit}"
        raise SubscriptionLimitExceeded(
            f"{label} limit reached: {available_label} remaining on the "
            "current plan. Upgrade the plan or reduce usage and retry."
        )


def enforce_event_creation_limit(studio):
    studio = acquire_studio_quota_lock(studio.pk)
    subscription = _require_writable_subscription(studio)
    used = Event.objects.filter(studio=studio).exclude(
        status=EventStatus.ARCHIVED
    ).count()
    _ensure_within_limit(
        "Event",
        used,
        1,
        subscription.plan.max_events,
        "events",
    )


def enforce_upload_limits(studio, incoming_bytes, media_type, derivative_bytes=0):
    studio = acquire_studio_quota_lock(studio.pk)
    subscription = _require_writable_subscription(studio)
    usage = usage_snapshot(studio, subscription=subscription)
    _ensure_within_limit(
        "Storage",
        usage["storage_used_bytes"],
        incoming_bytes + derivative_bytes,
        usage["limits"]["storage_limit_bytes"],
        "bytes",
    )
    if media_type == MediaType.IMAGE:
        _ensure_within_limit(
            "Photo",
            usage["photos_uploaded"],
            1,
            subscription.plan.max_photos,
            "photos",
        )


def enforce_storage_limit(
    studio,
    incoming_bytes,
    derivative_bytes=0,
    replacing_bytes=0,
):
    studio = acquire_studio_quota_lock(studio.pk)
    subscription = _require_writable_subscription(studio)
    usage = usage_snapshot(studio, subscription=subscription)
    _ensure_within_limit(
        "Storage",
        max(usage["storage_used_bytes"] - replacing_bytes, 0),
        incoming_bytes + derivative_bytes,
        usage["limits"]["storage_limit_bytes"],
        "bytes",
    )


def reserve_ai_processing_usage(studio, photos):
    """Meter unique images once per subscription; a retry never consumes a second unit."""
    from subscriptions.models import AIProcessingUsageRecord

    studio = acquire_studio_quota_lock(studio.pk)
    subscription = _require_writable_subscription(studio)
    photo_ids = {photo.pk for photo in photos}
    existing_ids = set(
        AIProcessingUsageRecord.objects.filter(
            studio=studio,
            studio_subscription=subscription,
            photo_id__in=photo_ids,
        ).values_list("photo_id", flat=True)
    )
    additional = len(photo_ids - existing_ids)
    used = AIProcessingUsageRecord.objects.filter(
        studio=studio,
        studio_subscription=subscription,
    ).values("photo_id").distinct().count()
    limit = subscription.plan.ai_face_processing_limit
    if limit is None:
        raise SubscriptionLimitExceeded(
            "AI photo-processing is disabled because this plan has no finite "
            "AI photo limit configured. Ask a Super Admin to set one."
        )
    remaining = max(limit - used, 0)
    if additional > remaining:
        raise SubscriptionLimitExceeded(
            f"AI photo-processing limit reached: configured limit {limit} photos, "
            f"{used} used, {remaining} remaining on the current subscription; "
            f"{additional} requested."
        )
    records = {}
    for photo in photos:
        record, _ = AIProcessingUsageRecord.objects.get_or_create(
            studio_subscription=subscription,
            studio=studio,
            photo_id=photo.pk,
        )
        records[photo.pk] = record
    return records


def check_photographer_membership_limit(studio, user, member_role, is_active=True):
    """Check a photographer-count transition under the studio quota lock."""
    if not is_active or member_role not in (
        StudioMemberRole.OWNER,
        StudioMemberRole.PHOTOGRAPHER,
    ):
        return
    studio = acquire_studio_quota_lock(studio.pk)
    already_counted = studio.memberships.filter(
        user=user,
        is_active=True,
        member_role__in=[
            StudioMemberRole.OWNER,
            StudioMemberRole.PHOTOGRAPHER,
        ],
    ).exists()
    if already_counted:
        return
    subscription = _require_writable_subscription(studio)
    used = _active_photographer_count(studio)
    _ensure_within_limit(
        "Photographer",
        used,
        1,
        subscription.plan.max_photographers,
        "photographers",
    )
