"""Subscription plans, studio billing history, payments, and billing audit records."""

from django.conf import settings
from django.db import models

from common.models import TenantOwnedModel, TimeStampedUUIDModel


class BillingCycle(models.TextChoices):
    MONTHLY = "monthly", "Monthly"
    YEARLY = "yearly", "Yearly"


class SubscriptionStatus(models.TextChoices):
    TRIALING = "trialing", "Trialing"
    ACTIVE = "active", "Active"
    PAST_DUE = "past_due", "Past due"
    CANCELLED = "cancelled", "Cancelled"
    EXPIRED = "expired", "Expired"


class PaymentStatus(models.TextChoices):
    CREATED = "created", "Created"
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class SubscriptionPlan(TimeStampedUUIDModel):
    """Super-Admin-configured limits and pricing for one billing period."""

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=100, unique=True, db_index=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="INR")
    billing_cycle = models.CharField(
        max_length=10,
        choices=BillingCycle.choices,
        default=BillingCycle.MONTHLY,
    )
    max_events = models.PositiveIntegerField(null=True, blank=True)
    storage_limit_gb = models.PositiveIntegerField(null=True, blank=True)
    max_photos = models.PositiveIntegerField(null=True, blank=True)
    ai_face_processing_limit = models.PositiveIntegerField(default=0)
    max_photographers = models.PositiveIntegerField(null=True, blank=True)
    trial_days = models.PositiveSmallIntegerField(default=0)
    features = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    price_monthly = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    price_yearly = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    storage_limit_mb = models.PositiveIntegerField(default=1024)
    max_photos_per_event = models.PositiveIntegerField(default=500)
    ai_face_search_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["price", "name", "billing_cycle"]

    def __str__(self):
        return f"{self.name} ({self.currency} {self.price}/{self.billing_cycle})"


class StudioSubscription(TenantOwnedModel):
    """One historical plan period for a studio."""

    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    status = models.CharField(
        max_length=20,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.ACTIVE,
        db_index=True,
    )
    start_date = models.DateTimeField()
    end_date = models.DateTimeField(null=True, blank=True)
    trial_end_date = models.DateTimeField(null=True, blank=True)
    auto_renew = models.BooleanField(default=False)
    cancellation_date = models.DateTimeField(null=True, blank=True)
    billing_cycle = models.CharField(
        max_length=10,
        choices=BillingCycle.choices,
        default=BillingCycle.MONTHLY,
    )

    class Meta:
        ordering = ["-start_date", "-created_at"]
        indexes = [
            models.Index(fields=["studio", "status"]),
            models.Index(fields=["status", "end_date"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["studio"],
                condition=models.Q(
                    status__in=[
                        SubscriptionStatus.TRIALING,
                        SubscriptionStatus.ACTIVE,
                        SubscriptionStatus.PAST_DUE,
                    ]
                ),
                name="one_current_subscription_per_studio",
            )
        ]

    def __str__(self):
        return f"{self.studio.name} - {self.plan.name} ({self.status})"


class Payment(TenantOwnedModel):
    """Payment ledger; only server-verified gateway results become successful."""

    studio_subscription = models.ForeignKey(
        StudioSubscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    payment_gateway = models.CharField(max_length=32, default="razorpay")
    gateway_order_id = models.CharField(
        max_length=160,
        unique=True,
        null=True,
        blank=True,
    )
    gateway_payment_id = models.CharField(
        max_length=160,
        unique=True,
        null=True,
        blank=True,
    )
    transaction_id = models.CharField(max_length=160, blank=True)
    status = models.CharField(
        max_length=16,
        choices=PaymentStatus.choices,
        default=PaymentStatus.CREATED,
        db_index=True,
    )
    payment_method = models.CharField(max_length=40, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    provider = models.CharField(max_length=50, default="manual")
    provider_reference = models.CharField(
        max_length=160,
        unique=True,
        null=True,
        blank=True,
        default=None,
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["studio", "status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.studio.name} - {self.currency} {self.amount} ({self.status})"


class SubscriptionAuditLog(TimeStampedUUIDModel):
    """Immutable explanation of admin, owner, and payment-driven plan changes."""

    studio = models.ForeignKey(
        "accounts.PhotographerStudio",
        on_delete=models.CASCADE,
        related_name="subscription_audit_logs",
    )
    subscription = models.ForeignKey(
        StudioSubscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscription_audit_logs",
    )
    action = models.CharField(max_length=40)
    reason = models.TextField()
    previous_end_date = models.DateTimeField(null=True, blank=True)
    new_end_date = models.DateTimeField(null=True, blank=True)
    previous_plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_previous_changes",
    )
    new_plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_new_changes",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["studio", "created_at"])]


class GatewayWebhookEvent(TimeStampedUUIDModel):
    """Deduplicates verified gateway deliveries without retaining raw payloads."""

    event_id = models.CharField(max_length=200, unique=True)
    event_type = models.CharField(max_length=80)
    payload_sha256 = models.CharField(max_length=64)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AIProcessingUsageRecord(TimeStampedUUIDModel):
    """One metered source image per subscription period, including worker retries."""

    studio = models.ForeignKey(
        "accounts.PhotographerStudio",
        on_delete=models.CASCADE,
        related_name="ai_processing_usage",
    )
    studio_subscription = models.ForeignKey(
        StudioSubscription,
        on_delete=models.CASCADE,
        related_name="ai_processing_usage",
    )
    photo_id = models.UUIDField()
    faces_processed = models.PositiveIntegerField(default=0)
    queued_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["queued_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["studio_subscription", "photo_id"],
                name="unique_metered_photo_per_subscription",
            )
        ]
        indexes = [models.Index(fields=["studio", "queued_at"])]


class SubscriptionNotification(TimeStampedUUIDModel):
    """Idempotent email outbox record; delivery requires configured email settings."""

    studio = models.ForeignKey(
        "accounts.PhotographerStudio",
        on_delete=models.CASCADE,
        related_name="subscription_notifications",
    )
    recipient_email = models.EmailField()
    event_key = models.CharField(max_length=180)
    event_type = models.CharField(max_length=40)
    subject = models.CharField(max_length=200)
    message = models.TextField()
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["studio", "recipient_email", "event_key"],
                name="unique_subscription_notification_recipient",
            )
        ]
        indexes = [models.Index(fields=["sent_at", "created_at"])]
