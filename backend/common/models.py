"""Abstract base models and multi-tenant queryset helpers."""

import uuid

from django.db import models


class TimeStampedUUIDModel(models.Model):
    """
    PostgreSQL-friendly abstract base model using UUID primary keys
    and automatic creation/update timestamps.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantQuerySet(models.QuerySet):
    """QuerySet enforcing explicit studio-level tenant scoping."""

    def for_studio(self, studio):
        studio_id = getattr(studio, "id", studio)
        return self.filter(studio_id=studio_id)


class TenantManager(models.Manager):
    """Manager exposing tenant-scoped queries."""

    def get_queryset(self):
        return TenantQuerySet(self.model, using=self._db)

    def for_studio(self, studio):
        return self.get_queryset().for_studio(studio)


class TenantOwnedModel(TimeStampedUUIDModel):
    """
    Abstract base model for all photographer-owned records.
    Enforces a mandatory foreign key to PhotographerStudio for strict data isolation.
    """

    studio = models.ForeignKey(
        "accounts.PhotographerStudio",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
        db_index=True,
    )

    objects = TenantManager()

    class Meta:
        abstract = True
