"""Database models for photos, face embeddings, selfie searches, favorites, and downloads."""

import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from common.models import TenantOwnedModel, TimeStampedUUIDModel
from events.models import Event
from galleries.storage import private_media_storage


class AIProcessingStatus(models.TextChoices):
    DISABLED = "DISABLED", "Disabled"
    PENDING = "PENDING", "Pending"
    PROCESSING = "PROCESSING", "Processing"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"


class SelfieSearchStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    PROCESSING = "PROCESSING", "Processing"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"


class MediaType(models.TextChoices):
    IMAGE = "image", "Image"
    VIDEO = "video", "Video"


class MediaProcessingStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"


def event_photo_upload_path(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return (
        f"studios/{instance.studio_id}/events/{instance.event_id}/assets/"
        f"{uuid.uuid4().hex}{extension}"
    )


def event_thumb_upload_path(instance, filename):
    return (
        f"studios/{instance.studio_id}/events/{instance.event_id}/thumbnails/"
        f"{uuid.uuid4().hex}.jpg"
    )


def selfie_upload_path(instance, filename):
    return f"studios/{instance.studio_id}/events/{instance.event_id}/selfies/{filename}"


class Photo(TenantOwnedModel):
    """Media asset. The Photo name remains compatible with existing AI relations."""

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="photos",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_photos",
    )
    image_file = models.FileField(
        storage=private_media_storage,
        upload_to=event_photo_upload_path,
        max_length=512,
    )
    thumbnail_file = models.FileField(
        storage=private_media_storage,
        upload_to=event_thumb_upload_path,
        blank=True,
        max_length=512,
    )
    original_filename = models.CharField(max_length=255)
    file_size_bytes = models.BigIntegerField(default=0)
    mime_type = models.CharField(max_length=127, blank=True)
    media_type = models.CharField(
        max_length=10,
        choices=MediaType.choices,
        default=MediaType.IMAGE,
        db_index=True,
    )
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    duration = models.FloatField(null=True, blank=True)
    uploaded_at = models.DateTimeField(default=timezone.now, db_index=True)
    processing_status = models.CharField(
        max_length=20,
        choices=MediaProcessingStatus.choices,
        default=MediaProcessingStatus.PENDING,
        db_index=True,
    )
    is_published = models.BooleanField(default=False, db_index=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    ai_status = models.CharField(
        max_length=20,
        choices=AIProcessingStatus.choices,
        default=AIProcessingStatus.DISABLED,
        db_index=True,
    )
    faces_detected_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["studio", "event", "ai_status"]),
            models.Index(fields=["studio", "event", "media_type"]),
            models.Index(fields=["event", "processing_status"]),
            models.Index(fields=["event", "is_deleted", "is_published"]),
        ]

    def clean(self):
        super().clean()
        if self.event_id and self.studio_id and self.event.studio_id != self.studio_id:
            raise ValidationError(
                {"studio": "The selected event does not belong to this studio."}
            )

    def save(self, *args, **kwargs):
        if self.event_id and self.studio_id:
            if not Event.objects.filter(
                pk=self.event_id,
                studio_id=self.studio_id,
            ).exists():
                raise ValidationError(
                    {"studio": "The selected event does not belong to this studio."}
                )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Media assets must be archived instead of permanently deleted.")

    @property
    def file(self):
        """Public media-asset name for the retained legacy image field."""
        return self.image_file

    @file.setter
    def file(self, value):
        self.image_file = value

    @property
    def thumbnail(self):
        return self.thumbnail_file

    @thumbnail.setter
    def thumbnail(self, value):
        self.thumbnail_file = value

    @property
    def file_size(self):
        return self.file_size_bytes

    @file_size.setter
    def file_size(self, value):
        self.file_size_bytes = value

    def __str__(self):
        return f"{self.original_filename} ({self.event.title})"


MediaAsset = Photo


class UploadBatchStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    UPLOADING = "uploading", "Uploading"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    PARTIALLY_FAILED = "partially_failed", "Partially failed"
    FAILED = "failed", "Failed"


class UploadBatch(TimeStampedUUIDModel):
    studio = models.ForeignKey(
        "accounts.PhotographerStudio",
        on_delete=models.CASCADE,
        related_name="upload_batches",
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="upload_batches",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="media_upload_batches",
    )
    total_files = models.PositiveIntegerField(default=0)
    successful_files = models.PositiveIntegerField(default=0)
    failed_files = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=24,
        choices=UploadBatchStatus.choices,
        default=UploadBatchStatus.PENDING,
        db_index=True,
    )
    started_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["studio", "event", "status"])]

    def clean(self):
        super().clean()
        if self.event_id and self.studio_id and self.event.studio_id != self.studio_id:
            raise ValidationError(
                {"studio": "The selected event does not belong to this studio."}
            )

    def save(self, *args, **kwargs):
        if self.event_id and self.studio_id:
            if not Event.objects.filter(
                pk=self.event_id,
                studio_id=self.studio_id,
            ).exists():
                raise ValidationError(
                    {"studio": "The selected event does not belong to this studio."}
                )
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Upload batch {self.pk} ({self.status})"


class UploadBatchFileStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    UPLOADING = "uploading", "Uploading"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"


class UploadBatchFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    batch = models.ForeignKey(
        UploadBatch,
        on_delete=models.CASCADE,
        related_name="files",
    )
    client_file_id = models.UUIDField()
    original_filename = models.CharField(max_length=255)
    media_asset = models.ForeignKey(
        Photo,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="upload_batch_files",
    )
    status = models.CharField(
        max_length=16,
        choices=UploadBatchFileStatus.choices,
        default=UploadBatchFileStatus.PENDING,
        db_index=True,
    )
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "client_file_id"],
                name="unique_client_file_per_upload_batch",
            ),
        ]
        indexes = [models.Index(fields=["batch", "status"])]

    def clean(self):
        super().clean()
        if self.media_asset_id and self.batch_id:
            asset = self.media_asset
            batch = self.batch
            if asset.event_id != batch.event_id or asset.studio_id != batch.studio_id:
                raise ValidationError(
                    {"media_asset": "The media asset must belong to this upload batch."}
                )

    def __str__(self):
        return f"{self.original_filename} ({self.status})"


class CustomerSelfieSearch(TenantOwnedModel):
    """Customer selfie search job within a specific event."""

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="selfie_searches",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="selfie_searches",
    )
    guest_session_token = models.CharField(max_length=64, blank=True, db_index=True)
    selfie_file = models.FileField(upload_to=selfie_upload_path, max_length=512)
    status = models.CharField(
        max_length=20,
        choices=SelfieSearchStatus.choices,
        default=SelfieSearchStatus.PENDING,
        db_index=True,
    )
    matched_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]


class PhotoMatch(TenantOwnedModel):
    """Matched photograph returned for a CustomerSelfieSearch."""

    search = models.ForeignKey(
        CustomerSelfieSearch,
        on_delete=models.CASCADE,
        related_name="matches",
    )
    photo = models.ForeignKey(
        Photo,
        on_delete=models.CASCADE,
        related_name="selfie_matches",
    )
    similarity_score = models.FloatField(db_index=True)

    class Meta:
        ordering = ["-similarity_score"]
        constraints = [
            models.UniqueConstraint(
                fields=["search", "photo"],
                name="unique_photo_per_search",
            ),
        ]


class FavoritePhoto(TenantOwnedModel):
    """Customer-bookmarked favorite photograph."""

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="favorites",
    )
    photo = models.ForeignKey(
        Photo,
        on_delete=models.CASCADE,
        related_name="favorited_by",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="favorite_photos",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["photo", "customer"],
                name="unique_favorite_per_customer",
            ),
        ]


class DownloadLog(TenantOwnedModel):
    """Audit log of customer/guest photo downloads for photographer analytics."""

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="download_logs",
    )
    photo = models.ForeignKey(
        Photo,
        on_delete=models.CASCADE,
        related_name="download_logs",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="download_logs",
    )
    guest_session_token = models.CharField(max_length=64, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["studio", "event", "created_at"]),
        ]
