"""Database models for events, gallery access settings, and participation."""

import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.utils import timezone
from django.utils.text import slugify

from common.models import TenantOwnedModel, TimeStampedUUIDModel
from galleries.storage import private_media_storage
from events.qr_validation import qr_colors_are_scannable


def generate_access_code():
    return secrets.token_urlsafe(12)


def generate_public_token():
    return secrets.token_urlsafe(32)


def event_cover_upload_path(instance, filename):
    return f"events/{instance.studio_id}/{instance.public_token}/cover/{filename}"


def event_qr_upload_path(instance, filename):
    return f"events/{instance.event_id}/qr-codes/{instance.qr_token}.png"


class EventStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PROCESSING = "processing", "Processing"
    PUBLISHED = "published", "Published"
    ARCHIVED = "archived", "Archived"


class EventType(models.TextChoices):
    WEDDING = "wedding", "Wedding"
    BIRTHDAY = "birthday", "Birthday"
    ENGAGEMENT = "engagement", "Engagement"
    CORPORATE = "corporate", "Corporate"
    PRE_WEDDING = "pre_wedding", "Pre-wedding"
    OTHER = "other", "Other"


class Event(TenantOwnedModel):
    """Photography event owned by one studio and isolated by its studio FK."""

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220)
    public_token = models.CharField(
        max_length=64,
        unique=True,
        default=generate_public_token,
        db_index=True,
    )
    event_type = models.CharField(
        max_length=20,
        choices=EventType.choices,
        default=EventType.OTHER,
        db_index=True,
    )
    description = models.TextField(blank=True)
    event_date = models.DateField(null=True, blank=True, db_index=True)
    location = models.CharField(max_length=200, blank=True)
    cover_image = models.ImageField(
        upload_to=event_cover_upload_path,
        blank=True,
        max_length=255,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_events",
    )
    access_code = models.CharField(
        max_length=32,
        unique=True,
        default=generate_access_code,
        db_index=True,
    )
    pin_code = models.CharField(max_length=12, blank=True)
    qr_code_file = models.FileField(upload_to="qr_codes/%Y/%m/", blank=True)
    status = models.CharField(
        max_length=20,
        choices=EventStatus.choices,
        default=EventStatus.DRAFT,
        db_index=True,
    )
    is_public_gallery = models.BooleanField(default=False)
    allow_downloads = models.BooleanField(default=True)

    class Meta:
        ordering = ["-event_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["studio", "slug"],
                name="unique_event_slug_per_studio",
            ),
        ]
        indexes = [
            models.Index(fields=["studio", "status"]),
            models.Index(fields=["studio", "event_type", "event_date"]),
        ]

    def save(self, *args, **kwargs):
        creating = self._state.adding
        with transaction.atomic():
            if not creating and self.status == EventStatus.PUBLISHED:
                previous_status = (
                    Event.objects.filter(pk=self.pk)
                    .values_list("status", flat=True)
                    .first()
                )
                if previous_status == EventStatus.ARCHIVED:
                    raise ValidationError(
                        "Restore an archived event before publishing it."
                    )
            if not self.slug:
                base_slug = slugify(self.title)[:200] or "event"
                candidate = base_slug
                while Event.objects.filter(
                    studio_id=self.studio_id,
                    slug=candidate,
                ).exclude(pk=self.pk).exists():
                    candidate = f"{base_slug}-{secrets.token_hex(3)}"
                self.slug = candidate
            super().save(*args, **kwargs)
            if creating:
                EventSettings.objects.get_or_create(
                    event=self,
                    defaults={
                        "allow_download": self.allow_downloads,
                    },
                )

    def delete(self, *args, **kwargs):
        from galleries.models import CustomerSelfieSearch, Photo

        stored_files = []

        def remember_file(file_field):
            if file_field and file_field.name:
                stored_files.append((file_field.storage, file_field.name))

        remember_file(self.cover_image)
        remember_file(self.qr_code_file)
        for qr_code in self.qr_codes.all().only("qr_image"):
            remember_file(qr_code.qr_image)
        for photo in Photo.objects.filter(event_id=self.pk).only(
            "image_file",
            "thumbnail_file",
        ):
            remember_file(photo.image_file)
            remember_file(photo.thumbnail_file)
        for selfie_search in CustomerSelfieSearch.objects.filter(
            event_id=self.pk
        ).only("selfie_file"):
            remember_file(selfie_search.selfie_file)

        using = kwargs.get("using") or self._state.db
        with transaction.atomic(using=using):
            result = super().delete(*args, **kwargs)
            if stored_files:
                def delete_stored_files():
                    for storage, name in stored_files:
                        storage.delete(name)

                transaction.on_commit(delete_stored_files, using=using)
        return result

    def __str__(self):
        return f"{self.title} ({self.studio.studio_name})"


class EventAccessType(models.TextChoices):
    PUBLIC_LINK = "public_link", "Public link"
    PASSWORD_PROTECTED = "password_protected", "Password protected"


class EventSettings(TimeStampedUUIDModel):
    """Per-event gallery access controls; password_hash is never serialized."""

    event = models.OneToOneField(
        Event,
        on_delete=models.CASCADE,
        related_name="settings",
    )
    access_type = models.CharField(
        max_length=24,
        choices=EventAccessType.choices,
        default=EventAccessType.PUBLIC_LINK,
    )
    password_hash = models.CharField(max_length=128, blank=True)
    expiry_date = models.DateTimeField(null=True, blank=True, db_index=True)
    allow_download = models.BooleanField(default=True)
    allow_ai_people = models.BooleanField(default=True)
    face_processing_enabled = models.BooleanField(default=False)
    allow_video_view = models.BooleanField(default=False)
    allow_gallery_view = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["event__title"]

    def set_password(self, raw_password):
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        return bool(self.password_hash) and check_password(
            raw_password,
            self.password_hash,
        )

    def save(self, *args, **kwargs):
        if self.password_hash:
            try:
                identify_hasher(self.password_hash)
            except ValueError:
                self.password_hash = make_password(self.password_hash)

        with transaction.atomic():
            super().save(*args, **kwargs)
            event = Event.objects.get(pk=self.event_id)
            event.allow_downloads = self.allow_download
            event.is_public_gallery = bool(
                self.is_active
                and self.allow_gallery_view
                and event.status == EventStatus.PUBLISHED
                and (self.expiry_date is None or self.expiry_date > timezone.now())
            )
            event.save(
                update_fields=[
                    "allow_downloads",
                    "is_public_gallery",
                    "updated_at",
                ]
            )

    def clean(self):
        super().clean()
        if (
            self.access_type == EventAccessType.PASSWORD_PROTECTED
            and not self.password_hash
        ):
            raise ValidationError(
                {"password_hash": "A password is required for protected galleries."}
            )

    def is_gallery_available(self, at=None):
        now = at or timezone.now()
        return bool(
            self.is_active
            and self.allow_gallery_view
            and (self.expiry_date is None or self.expiry_date > now)
            and self.event.status == EventStatus.PUBLISHED
            and self.event.is_public_gallery
            and self.event.studio.is_active
        )

    def __str__(self):
        return f"Settings for {self.event.title}"


class EventQRCode(TimeStampedUUIDModel):
    """Private, independently revocable QR resolver for an event gallery."""

    ERROR_CORRECTION_LEVELS = [
        ("L", "Low (7%)"),
        ("M", "Medium (15%)"),
        ("Q", "Quartile (25%)"),
        ("H", "High (30%)"),
    ]

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="qr_codes",
    )
    qr_token = models.CharField(
        max_length=64,
        unique=True,
        default=generate_public_token,
        editable=False,
    )
    qr_image = models.FileField(
        storage=private_media_storage,
        upload_to=event_qr_upload_path,
        blank=True,
        max_length=255,
    )
    target_url = models.URLField(max_length=600)
    box_size = models.PositiveSmallIntegerField(
        default=10,
        validators=[MinValueValidator(4), MaxValueValidator(16)],
    )
    error_correction = models.CharField(
        max_length=1,
        choices=ERROR_CORRECTION_LEVELS,
        default="M",
    )
    foreground_color = models.CharField(
        max_length=7,
        default="#111827",
        validators=[
            RegexValidator(
                regex=r"^#[0-9A-Fa-f]{6}$",
                message="Use a six-digit hexadecimal color such as #111827.",
            )
        ],
    )
    background_color = models.CharField(
        max_length=7,
        default="#FFFFFF",
        validators=[
            RegexValidator(
                regex=r"^#[0-9A-Fa-f]{6}$",
                message="Use a six-digit hexadecimal color such as #FFFFFF.",
            )
        ],
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["event", "is_active"]),
            models.Index(fields=["event", "created_at"]),
        ]

    def clean(self):
        super().clean()
        if self.event_id and self.target_url:
            if not self.target_url.startswith(("http://", "https://")):
                raise ValidationError(
                    {"target_url": "The QR target must use HTTP or HTTPS."}
                )
        if not qr_colors_are_scannable(
            self.foreground_color,
            self.background_color,
        ):
            raise ValidationError(
                {"foreground_color": "QR colors must have a contrast ratio of at least 4.5:1."}
            )

    def __str__(self):
        return f"QR code for {self.event.title} ({self.pk})"


class EventParticipant(TenantOwnedModel):
    """Records registered customers or guest sessions accessing an event."""

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="participants",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="event_participations",
    )
    guest_session_token = models.CharField(max_length=64, blank=True, db_index=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-joined_at"]

    def __str__(self):
        identity = self.customer.email if self.customer else f"Guest:{self.guest_session_token[:8]}"
        return f"{identity} -> {self.event.title}"
