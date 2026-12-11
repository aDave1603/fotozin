from rest_framework import serializers

from subscriptions.models import (
    Payment,
    StudioSubscription,
    SubscriptionPlan,
)


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    subscribed_studios = serializers.IntegerField(read_only=True, required=False)
    ai_face_processing_limit = serializers.IntegerField(
        min_value=0,
        required=False,
        default=0,
        allow_null=False,
    )

    class Meta:
        model = SubscriptionPlan
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "price",
            "currency",
            "billing_cycle",
            "max_events",
            "storage_limit_gb",
            "max_photos",
            "ai_face_processing_limit",
            "max_photographers",
            "trial_days",
            "features",
            "is_active",
            "subscribed_studios",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_currency(self, value):
        if value != "INR":
            raise serializers.ValidationError("Only INR billing is currently supported.")
        return value

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Price cannot be negative.")
        return value


class StudioSubscriptionSerializer(serializers.ModelSerializer):
    plan = SubscriptionPlanSerializer(read_only=True)

    class Meta:
        model = StudioSubscription
        fields = [
            "id",
            "studio",
            "plan",
            "status",
            "billing_cycle",
            "start_date",
            "end_date",
            "trial_end_date",
            "auto_renew",
            "cancellation_date",
            "created_at",
            "updated_at",
        ]


class PaymentSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "studio",
            "studio_subscription",
            "plan",
            "plan_name",
            "amount",
            "currency",
            "payment_gateway",
            "gateway_order_id",
            "gateway_payment_id",
            "transaction_id",
            "status",
            "payment_method",
            "paid_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
