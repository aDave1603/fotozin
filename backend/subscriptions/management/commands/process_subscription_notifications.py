from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from subscriptions.models import StudioSubscription, SubscriptionStatus
from subscriptions.notifications import (
    deliver_pending_notifications,
    queue_studio_notification,
)
from subscriptions.services import get_current_subscription
from subscriptions.usage import GIBIBYTE, usage_snapshot


class Command(BaseCommand):
    help = "Queue due subscription notices and deliver the billing notification outbox."

    def handle(self, *args, **options):
        now = timezone.now()
        subscriptions = StudioSubscription.objects.filter(
            status__in=[SubscriptionStatus.ACTIVE, SubscriptionStatus.TRIALING]
        ).select_related("studio", "plan")
        for subscription in subscriptions.iterator():
            if get_current_subscription(subscription.studio) is None:
                continue
            trial_deadline = subscription.trial_end_date
            if (
                subscription.status == SubscriptionStatus.TRIALING
                and trial_deadline
                and now < trial_deadline <= now + timedelta(days=3)
            ):
                queue_studio_notification(
                    subscription.studio,
                    "trial_ending",
                    f"trial-ending:{subscription.pk}:{trial_deadline.date()}",
                    "Your FotoZin trial is ending soon",
                    f"The {subscription.plan.name} trial for {subscription.studio.name} "
                    f"ends on {trial_deadline:%Y-%m-%d}. Choose a plan to keep write access.",
                )
            deadline = subscription.end_date
            if deadline and now < deadline <= now + timedelta(days=7):
                queue_studio_notification(
                    subscription.studio,
                    "renewal_approaching",
                    f"renewal-approaching:{subscription.pk}:{deadline.date()}",
                    "Your FotoZin subscription is nearing expiry",
                    f"The {subscription.plan.name} subscription for {subscription.studio.name} "
                    f"ends on {deadline:%Y-%m-%d}. Renew it to keep write access.",
                )

            usage = usage_snapshot(subscription.studio, subscription)
            for label, consumed, limit, unit in (
                (
                    "storage",
                    usage["storage_used_bytes"],
                    usage["limits"]["storage_limit_bytes"],
                    "bytes",
                ),
                (
                    "events",
                    usage["events_created"],
                    usage["limits"]["max_events"],
                    "events",
                ),
                (
                    "photos",
                    usage["photos_uploaded"],
                    usage["limits"]["max_photos"],
                    "photos",
                ),
                (
                    "AI photo processing",
                    usage["ai_photos_processed"],
                    usage["limits"]["ai_face_processing_limit"],
                    "photos",
                ),
                (
                    "photographers",
                    usage["active_photographers"],
                    usage["limits"]["max_photographers"],
                    "photographers",
                ),
            ):
                if limit is None or limit == 0 or consumed * 100 < limit * 80:
                    continue
                displayed_used = (
                    f"{consumed / GIBIBYTE:.2f} GiB"
                    if unit == "bytes"
                    else f"{consumed} {unit}"
                )
                displayed_limit = (
                    f"{limit / GIBIBYTE:.2f} GiB"
                    if unit == "bytes"
                    else f"{limit} {unit}"
                )
                queue_studio_notification(
                    subscription.studio,
                    "usage_approaching_limit",
                    f"usage-limit:{subscription.pk}:{label}",
                    "FotoZin plan usage is approaching its limit",
                    f"{subscription.studio.name} has used {displayed_used} of "
                    f"{displayed_limit} for {label}. Review usage or choose a plan "
                    "with more capacity.",
                )

        result = deliver_pending_notifications()
        self.stdout.write(
            self.style.SUCCESS(
                f"Sent {result['sent']} notification(s); "
                f"{result['queued']} remain queued "
                f"(email disabled: {result['disabled']})."
            )
        )
