"""Default subscription assignment for studios created after the Phase 10 migration."""

from django.core.exceptions import ValidationError
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from accounts.models import PhotographerStudio
from subscriptions.models import (
    BillingCycle,
    StudioSubscription,
    SubscriptionPlan,
    SubscriptionStatus,
)


@receiver(post_save, sender=PhotographerStudio)
def create_default_studio_subscription(sender, instance, created, **kwargs):
    if not created:
        return
    plan = SubscriptionPlan.objects.filter(slug="free", is_active=True).first()
    if not plan:
        raise ValidationError(
            "An active Free subscription plan is required before creating studios."
        )
    StudioSubscription.objects.create(
        studio=instance,
        plan=plan,
        billing_cycle=plan.billing_cycle or BillingCycle.MONTHLY,
        status=SubscriptionStatus.ACTIVE,
        start_date=timezone.now(),
        auto_renew=False,
    )
