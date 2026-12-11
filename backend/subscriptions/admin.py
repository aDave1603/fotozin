"""Super-Admin billing administration; payment states remain gateway-owned."""

from django.contrib import admin
from django.db.models import Count, Q

from subscriptions.models import (
    GatewayWebhookEvent,
    Payment,
    StudioSubscription,
    SubscriptionAuditLog,
    SubscriptionNotification,
    SubscriptionPlan,
)


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "billing_cycle",
        "price",
        "currency",
        "subscribed_studios",
        "is_active",
        "updated_at",
    )
    list_filter = ("billing_cycle", "currency", "is_active")
    search_fields = ("name", "slug", "description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at", "subscribed_studios")
    fieldsets = (
        (None, {"fields": ("name", "slug", "description", "is_active")}),
        ("Billing", {"fields": ("price", "currency", "billing_cycle", "trial_days")}),
        (
            "Limits",
            {
                "fields": (
                    "max_events",
                    "storage_limit_gb",
                    "max_photos",
                    "ai_face_processing_limit",
                    "max_photographers",
                    "features",
                )
            },
        ),
        ("Audit", {"fields": ("created_at", "updated_at")}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _subscribed_studios=Count(
                "subscriptions__studio_id",
                filter=Q(
                    subscriptions__status__in=[
                        "trialing",
                        "active",
                        "past_due",
                    ]
                ),
                distinct=True,
            )
        )

    @admin.display(description="Current studios", ordering="_subscribed_studios")
    def subscribed_studios(self, obj):
        return obj._subscribed_studios

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StudioSubscription)
class StudioSubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "studio",
        "plan",
        "billing_cycle",
        "status",
        "start_date",
        "end_date",
        "auto_renew",
    )
    list_filter = ("status", "billing_cycle", "plan")
    search_fields = ("studio__name", "studio__slug", "plan__name")
    readonly_fields = tuple(field.name for field in StudioSubscription._meta.fields)
    autocomplete_fields = ("studio", "plan")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "studio",
        "amount",
        "currency",
        "payment_gateway",
        "status",
        "gateway_order_id",
        "gateway_payment_id",
        "paid_at",
    )
    list_filter = ("status", "payment_gateway", "currency")
    search_fields = (
        "studio__name",
        "gateway_order_id",
        "gateway_payment_id",
        "transaction_id",
    )
    readonly_fields = tuple(field.name for field in Payment._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SubscriptionAuditLog)
class SubscriptionAuditLogAdmin(admin.ModelAdmin):
    list_display = ("studio", "action", "actor", "created_at")
    list_filter = ("action", "created_at")
    search_fields = ("studio__name", "actor__email", "reason")
    readonly_fields = tuple(field.name for field in SubscriptionAuditLog._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GatewayWebhookEvent)
class GatewayWebhookEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "event_type", "processed_at", "created_at")
    search_fields = ("event_id", "event_type")
    readonly_fields = tuple(field.name for field in GatewayWebhookEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SubscriptionNotification)
class SubscriptionNotificationAdmin(admin.ModelAdmin):
    list_display = ("studio", "recipient_email", "event_type", "sent_at", "attempts")
    list_filter = ("event_type", "sent_at")
    search_fields = ("studio__name", "recipient_email", "event_key")
    readonly_fields = tuple(
        field.name for field in SubscriptionNotification._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
