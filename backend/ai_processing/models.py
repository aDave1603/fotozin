"""Event-scoped face-processing jobs, encrypted features, and people groups."""

import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from common.models import TenantOwnedModel, TimeStampedUUIDModel


def generate_public_person_token():
    return secrets.token_urlsafe(24)


class FaceJobStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    PARTIALLY_FAILED = "partially_failed", "Partially failed"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


class FaceJobPhotoStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"
    EXPIRED = "expired", "Expired"


class EventFaceConsent(TimeStampedUUIDModel):
    """Auditable event-level processing attestation; separate from guest visibility."""

    event = models.OneToOneField(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="face_processing_consent",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="face_processing_attestations",
    )
    confirmed_at = models.DateTimeField(default=timezone.now)
    notice_version = models.CharField(max_length=40)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="revoked_face_processing_attestations",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_active(self):
        return self.revoked_at is None

    def __str__(self):
        return f"Face processing attestation for {self.event_id}"


class FaceProcessingJob(TenantOwnedModel):
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="face_processing_jobs",
    )
    upload_batch = models.ForeignKey(
        "galleries.UploadBatch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="face_processing_jobs",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="face_processing_jobs",
    )
    status = models.CharField(
        max_length=24,
        choices=FaceJobStatus.choices,
        default=FaceJobStatus.QUEUED,
        db_index=True,
    )
    pipeline_version = models.CharField(max_length=80)
    total_photos = models.PositiveIntegerField(default=0)
    completed_photos = models.PositiveIntegerField(default=0)
    failed_photos = models.PositiveIntegerField(default=0)
    detected_faces = models.PositiveIntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["studio", "event", "status"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def clean(self):
        super().clean()
        if self.event_id and self.studio_id:
            if self.event.studio_id != self.studio_id:
                raise ValidationError(
                    {"studio": "The event does not belong to this studio."}
                )

    def save(self, *args, **kwargs):
        if self.event_id and self.studio_id:
            if self.event.studio_id != self.studio_id:
                raise ValidationError(
                    {"studio": "The event does not belong to this studio."}
                )
        super().save(*args, **kwargs)

    @property
    def progress_percent(self):
        if not self.total_photos:
            return 100 if self.status in (
                FaceJobStatus.COMPLETED,
                FaceJobStatus.FAILED,
                FaceJobStatus.CANCELLED,
            ) else 0
        processed = self.photo_items.filter(
            status__in=[
                FaceJobPhotoStatus.COMPLETED,
                FaceJobPhotoStatus.FAILED,
                FaceJobPhotoStatus.CANCELLED,
            ]
        ).count()
        return round(min(processed, self.total_photos) * 100 / self.total_photos)

    def __str__(self):
        return f"Face job for {self.event_id} ({self.status})"


class FaceProcessingJobPhoto(TimeStampedUUIDModel):
    job = models.ForeignKey(
        FaceProcessingJob,
        on_delete=models.CASCADE,
        related_name="photo_items",
    )
    usage_record = models.ForeignKey(
        "subscriptions.AIProcessingUsageRecord",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="job_items",
    )
    photo = models.ForeignKey(
        "galleries.Photo",
        on_delete=models.CASCADE,
        related_name="face_processing_records",
    )
    pipeline_version = models.CharField(max_length=80)
    status = models.CharField(
        max_length=16,
        choices=FaceJobPhotoStatus.choices,
        default=FaceJobPhotoStatus.QUEUED,
        db_index=True,
    )
    detected_face_count = models.PositiveIntegerField(default=0)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["photo", "pipeline_version"],
                name="unique_face_pipeline_per_photo",
            ),
        ]
        indexes = [models.Index(fields=["job", "status"])]

    def clean(self):
        super().clean()
        if self.job_id and self.photo_id:
            if (
                self.job.event_id != self.photo.event_id
                or self.job.studio_id != self.photo.studio_id
            ):
                raise ValidationError(
                    {"photo": "The photo does not belong to this job's event."}
                )


class DetectedFace(TenantOwnedModel):
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="detected_faces",
    )
    photo = models.ForeignKey(
        "galleries.Photo",
        on_delete=models.CASCADE,
        related_name="detected_faces",
    )
    job_photo = models.ForeignKey(
        FaceProcessingJobPhoto,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="detected_faces",
    )
    pipeline_version = models.CharField(max_length=80)
    ordinal = models.PositiveSmallIntegerField(default=0)
    bbox = models.JSONField(default=list)
    confidence = models.FloatField(default=0.0)
    encrypted_embedding = models.TextField()

    class Meta:
        ordering = ["photo_id", "ordinal"]
        constraints = [
            models.UniqueConstraint(
                fields=["photo", "pipeline_version", "ordinal"],
                name="unique_face_ordinal_per_pipeline",
            ),
        ]
        indexes = [
            models.Index(fields=["studio", "event", "pipeline_version"]),
            models.Index(fields=["event", "photo"]),
        ]

    def clean(self):
        super().clean()
        if self.event_id and self.photo_id:
            if (
                self.event_id != self.photo.event_id
                or self.studio_id != self.photo.studio_id
            ):
                raise ValidationError(
                    {"photo": "The face and photo must belong to this event."}
                )


class PersonGroup(TenantOwnedModel):
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="person_groups",
    )
    display_name = models.CharField(max_length=120, blank=True)
    public_token = models.CharField(
        max_length=64,
        unique=True,
        default=generate_public_person_token,
        editable=False,
    )
    pipeline_version = models.CharField(max_length=80)
    is_hidden = models.BooleanField(default=False, db_index=True)
    is_confirmed = models.BooleanField(default=False)
    cover_face = models.ForeignKey(
        DetectedFace,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cover_for_groups",
    )

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["studio", "event", "is_hidden"]),
        ]

    def clean(self):
        super().clean()
        if self.event_id and self.studio_id:
            if self.event.studio_id != self.studio_id:
                raise ValidationError(
                    {"studio": "The event does not belong to this studio."}
                )
        if self.cover_face_id and self.cover_face.event_id != self.event_id:
            raise ValidationError(
                {"cover_face": "The cover face must belong to this event."}
            )

    def __str__(self):
        return self.display_name or f"Person group {self.pk}"


class PersonGroupFace(TenantOwnedModel):
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="person_group_faces",
    )
    group = models.ForeignKey(
        PersonGroup,
        on_delete=models.CASCADE,
        related_name="face_assignments",
    )
    face = models.ForeignKey(
        DetectedFace,
        on_delete=models.CASCADE,
        related_name="group_assignments",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["face"],
                name="unique_person_group_assignment_per_face",
            ),
        ]
        indexes = [
            models.Index(fields=["studio", "event", "group"]),
        ]

    def clean(self):
        super().clean()
        if self.group_id and self.face_id:
            if (
                self.group.event_id != self.event_id
                or self.face.event_id != self.event_id
                or self.group.studio_id != self.studio_id
                or self.face.studio_id != self.studio_id
            ):
                raise ValidationError(
                    "Group, face, event, and studio must all match."
                )


class PersonGroupAuditLog(TenantOwnedModel):
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="person_group_audit_logs",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="person_group_audit_logs",
    )
    action = models.CharField(max_length=32)
    summary = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["event", "created_at"])]
