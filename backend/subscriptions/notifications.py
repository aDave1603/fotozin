"""Idempotent subscription notification outbox and email delivery service."""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from accounts.models import StudioMemberRole
from subscriptions.models import SubscriptionNotification


logger = logging.getLogger(__name__)


def queue_studio_notification(studio, event_type, event_key, subject, message):
    memberships = studio.memberships.filter(
        is_active=True,
        member_role=StudioMemberRole.OWNER,
        user__is_active=True,
    ).select_related("user")
    recipients = {membership.user.email for membership in memberships}
    if not recipients and studio.owner_id and studio.owner.is_active:
        recipients.add(studio.owner.email)
    notifications = []
    for recipient in recipients:
        notification, _ = SubscriptionNotification.objects.get_or_create(
            studio=studio,
            recipient_email=recipient,
            event_key=event_key,
            defaults={
                "event_type": event_type,
                "subject": subject,
                "message": message,
            },
        )
        notifications.append(notification)
    return notifications


def deliver_pending_notifications(limit=100):
    if not settings.SUBSCRIPTION_EMAIL_ENABLED:
        return {"sent": 0, "queued": SubscriptionNotification.objects.filter(
            sent_at__isnull=True
        ).count(), "disabled": True}

    sent = 0
    pending = SubscriptionNotification.objects.filter(
        sent_at__isnull=True,
    ).order_by("created_at")[:limit]
    for notification in pending:
        notification.attempts += 1
        try:
            send_mail(
                notification.subject,
                notification.message,
                settings.DEFAULT_FROM_EMAIL,
                [notification.recipient_email],
                fail_silently=False,
            )
        except Exception as exc:
            notification.last_error = str(exc)[:2000]
            notification.save(update_fields=["attempts", "last_error", "updated_at"])
            logger.exception(
                "Could not deliver subscription notification %s",
                notification.pk,
            )
            continue
        notification.sent_at = timezone.now()
        notification.last_error = ""
        notification.save(
            update_fields=["attempts", "sent_at", "last_error", "updated_at"]
        )
        sent += 1
    return {"sent": sent, "queued": max(pending.count() - sent, 0), "disabled": False}
