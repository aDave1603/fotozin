"""User, role, studio tenant, and retained legacy customer profile models."""

import re
import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.utils import timezone
from django.utils.text import slugify

from common.models import TimeStampedUUIDModel

phone_validator = RegexValidator(
    regex=r"^\+?[0-9][0-9\s().-]{6,28}$",
    message="Enter a valid phone number (digits, spaces, and + - ( ) only).",
)


def generate_unique_username(email, exclude_pk=None):
    """Build a unique username from the email local-part."""
    local = (email or "user").split("@")[0].lower()
    base = re.sub(r"[^\w.@+-]", "", local)[:140] or "user"
    candidate = base
    suffix = 1
    queryset = User.objects.all()
    while True:
        taken = queryset.filter(username=candidate)
        if exclude_pk is not None:
            taken = taken.exclude(pk=exclude_pk)
        if not taken.exists():
            return candidate
        tail = f"-{suffix}"
        candidate = f"{base[: 150 - len(tail)]}{tail}"
        suffix += 1


class UserRole(models.TextChoices):
    SUPER_ADMIN = "super_admin", "Super Admin"
    PHOTOGRAPHER = "photographer", "Photographer"


class UserManager(BaseUserManager):
    """Custom manager using email as the unique login identifier."""

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Users must provide an email address.")
        if not extra_fields.get("first_name"):
            raise ValueError("Users must provide a first name.")
        normalized_email = self.normalize_email(email).strip().lower()
        extra_fields.setdefault("is_active", True)
        extra_fields.pop("full_name", None)
        user = self.model(email=normalized_email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("role", UserRole.SUPER_ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_verified", True)

        if extra_fields.get("role") != UserRole.SUPER_ADMIN:
            raise ValueError("Superuser must have role=super_admin.")
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, TimeStampedUUIDModel):
    """Platform user supporting Super Admin and Photographer roles.

    Login uses email. ``username`` is a separate unique handle.
    ``is_superuser`` comes from PermissionsMixin.
    """

    username = models.CharField(
        max_length=150,
        unique=True,
        validators=[UnicodeUsernameValidator()],
    )
    email = models.EmailField(unique=True, db_index=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(
        max_length=30,
        blank=True,
        validators=[phone_validator],
    )
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.PHOTOGRAPHER,
        db_index=True,
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name"]

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["role", "is_active"]),
        ]

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        if not self.username:
            self.username = generate_unique_username(self.email, exclude_pk=self.pk)
        super().save(*args, **kwargs)

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def get_short_name(self):
        return self.first_name

    @property
    def full_name(self):
        return self.get_full_name()

    @property
    def studio(self):
        """Return one owned studio for compatibility with the legacy profile API."""
        membership = (
            self.studio_memberships.filter(
                is_active=True,
                member_role=StudioMemberRole.OWNER,
                studio__is_active=True,
            )
            .select_related("studio")
            .order_by("joined_at")
            .first()
        )
        if membership:
            return membership.studio
        return self.owned_studios.filter(is_active=True).first()

    def __str__(self):
        return f"{self.email} ({self.role})"


class PhotographerStudio(TimeStampedUUIDModel):
    """
    Tenant boundary for a photography business.
    Existing event, gallery, and subscription records retain this same relation.
    """

    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="owned_studios",
    )
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True, validators=[phone_validator])
    logo = models.FileField(upload_to="studios/logos/", blank=True)
    address = models.TextField(blank=True)
    description = models.TextField(blank=True)
    tagline = models.CharField(max_length=240, blank=True)
    bio = models.TextField(blank=True)
    website = models.URLField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True)
    storage_quota_mb = models.PositiveIntegerField(default=1024)
    storage_used_bytes = models.BigIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        creating = self._state.adding
        with transaction.atomic():
            if not self.slug:
                base_slug = slugify(self.name)[:140] or "studio"
                candidate = base_slug
                while PhotographerStudio.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                    candidate = f"{base_slug}-{uuid.uuid4().hex[:6]}"
                self.slug = candidate
            super().save(*args, **kwargs)
            if creating:
                StudioMembership.objects.create(
                    studio=self,
                    user_id=self.owner_id,
                    member_role=StudioMemberRole.OWNER,
                )

    @property
    def studio_name(self):
        """Legacy field alias used by existing event and subscription code."""
        return self.name

    def __str__(self):
        return f"{self.name} ({self.slug})"


# Public name for the evolved legacy studio model.
Studio = PhotographerStudio


class StudioMemberRole(models.TextChoices):
    OWNER = "owner", "Owner"
    PHOTOGRAPHER = "photographer", "Photographer"
    EDITOR = "editor", "Editor"
    MANAGER = "manager", "Manager"


class StudioMembership(models.Model):
    """Joins users to studios with a role and an independently revocable status."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    studio = models.ForeignKey(
        Studio,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="studio_memberships",
    )
    member_role = models.CharField(max_length=20, choices=StudioMemberRole.choices)
    joined_at = models.DateTimeField(default=timezone.now, editable=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["joined_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["studio", "user"],
                condition=models.Q(is_active=True),
                name="unique_active_studio_membership",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["studio", "is_active", "member_role"]),
        ]

    def save(self, *args, **kwargs):
        with transaction.atomic():
            Studio.objects.select_for_update().get(pk=self.studio_id)
            existing = None
            if self.pk:
                existing = (
                    StudioMembership.objects.filter(pk=self.pk)
                    .values("member_role", "is_active")
                    .first()
                )
            removing_active_owner = bool(
                existing
                and existing["is_active"]
                and existing["member_role"] == StudioMemberRole.OWNER
                and (
                    not self.is_active
                    or self.member_role != StudioMemberRole.OWNER
                )
            )
            if removing_active_owner:
                other_active_owners = StudioMembership.objects.filter(
                    studio_id=self.studio_id,
                    member_role=StudioMemberRole.OWNER,
                    is_active=True,
                ).exclude(pk=self.pk)
                if not other_active_owners.exists():
                    raise ValidationError(
                        "A studio must retain at least one active owner."
                    )
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            Studio.objects.select_for_update().get(pk=self.studio_id)
            if (
                self.is_active
                and self.member_role == StudioMemberRole.OWNER
                and not StudioMembership.objects.filter(
                    studio_id=self.studio_id,
                    member_role=StudioMemberRole.OWNER,
                    is_active=True,
                ).exclude(pk=self.pk).exists()
            ):
                raise ValidationError(
                    "A studio must retain at least one active owner."
                )
            return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.user.email} - {self.studio.name} ({self.member_role})"
class CustomerProfile(TimeStampedUUIDModel):
    """Retained profile data for legacy customer accounts; no guest login is provided."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )
    preferred_language = models.CharField(max_length=16, default="en")
    marketing_opt_in = models.BooleanField(default=False)

    def __str__(self):
        return f"CustomerProfile<{self.user.email}>"
