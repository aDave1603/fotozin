import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from common.models import TenantOwnedModel, TimeStampedUUIDModel


class GalleryVisitType(models.TextChoices):
    DIRECT = "direct", "Direct public link"
    QR = "qr", "QR code"


class GalleryVisit(TenantOwnedModel):
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="gallery_visits",
    )
    qr_code = models.ForeignKey(
        "events.EventQRCode",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="gallery_visits",
    )
    access_type = models.CharField(
        max_length=10,
        choices=GalleryVisitType.choices,
        default=GalleryVisitType.DIRECT,
        db_index=True,
    )
    session_hash = models.CharField(max_length=64, db_index=True)
    visited_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-visited_at"]
        indexes = [
            models.Index(fields=["studio", "event", "visited_at"]),
            models.Index(fields=["event", "qr_code", "visited_at"]),
        ]


class ActivityType(models.TextChoices):
    STUDIO_CREATED = "studio_created", "Studio created"
    EVENT_CREATED = "event_created", "Event created"
    EVENT_PUBLISHED = "event_published", "Gallery published"
    MEDIA_UPLOADED = "media_uploaded", "Media uploaded"
    AI_COMPLETED = "ai_completed", "AI processing completed"
    PEOPLE_REVIEWED = "people_reviewed", "People groups reviewed"
    QR_GENERATED = "qr_generated", "QR code generated"
    SUBSCRIPTION_CHANGED = "subscription_changed", "Subscription changed"
    PAYMENT_COMPLETED = "payment_completed", "Payment completed"


class ActivityLog(TenantOwnedModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="analytics_activity_logs",
    )
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    activity_type = models.CharField(
        max_length=32,
        choices=ActivityType.choices,
        db_index=True,
    )
    description = models.CharField(max_length=300)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["studio", "activity_type", "created_at"]),
            models.Index(fields=["event", "created_at"]),
        ]


def hash_gallery_session(session_id):
    return hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()
