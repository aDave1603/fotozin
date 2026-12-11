"""Subscription lifecycle and payment-state transitions."""

import calendar
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from subscriptions.models import (
    BillingCycle,
    Payment,
    PaymentStatus,
    StudioSubscription,
    SubscriptionAuditLog,
    SubscriptionStatus,
)
from subscriptions.notifications import queue_studio_notification
from subscriptions.usage import acquire_studio_quota_lock


def add_billing_cycle(start, billing_cycle):
    if billing_cycle == BillingCycle.YEARLY:
        target_year = start.year + 1
        target_day = min(start.day, calendar.monthrange(target_year, start.month)[1])
        return start.replace(year=target_year, day=target_day)
    target_month = start.month + 1
    target_year = start.year
    if target_month == 13:
        target_month = 1
        target_year += 1
    target_day = min(start.day, calendar.monthrange(target_year, target_month)[1])
    return start.replace(year=target_year, month=target_month, day=target_day)


def get_latest_subscription(studio):
    return (
        StudioSubscription.objects.filter(studio=studio)
        .select_related("plan")
        .order_by("-start_date", "-created_at")
        .first()
    )


def get_current_subscription(studio):
    subscription = (
        StudioSubscription.objects.filter(
            studio=studio,
            status__in=[
                SubscriptionStatus.TRIALING,
                SubscriptionStatus.ACTIVE,
                SubscriptionStatus.PAST_DUE,
            ],
        )
        .select_related("plan")
        .order_by("-start_date", "-created_at")
        .first()
    )
    if not subscription:
        return None

    now = timezone.now()
    trial_expired = (
        subscription.status == SubscriptionStatus.TRIALING
        and subscription.trial_end_date
        and subscription.trial_end_date <= now
    )
    term_expired = subscription.end_date and subscription.end_date <= now
    if trial_expired or term_expired:
        subscription.status = SubscriptionStatus.EXPIRED
        subscription.auto_renew = False
        subscription.save(update_fields=["status", "auto_renew", "updated_at"])
        queue_studio_notification(
            studio,
            "subscription_expired",
            f"subscription-expired:{subscription.pk}",
            "FotoZin subscription expired",
            f"The {subscription.plan.name} subscription for {studio.name} has expired. "
            "Choose a plan to restore limit-based write access. Existing data was not removed.",
        )
        return None
    return subscription


def _write_audit(
    studio,
    actor,
    action,
    reason,
    subscription=None,
    previous_end_date=None,
    new_end_date=None,
    previous_plan=None,
    new_plan=None,
):
    return SubscriptionAuditLog.objects.create(
        studio=studio,
        subscription=subscription,
        actor=actor,
        action=action,
        reason=reason,
        previous_end_date=previous_end_date,
        new_end_date=new_end_date,
        previous_plan=previous_plan,
        new_plan=new_plan,
    )


def replace_studio_subscription(studio, plan, actor=None, reason="Plan selected by studio"):
    """Apply a plan immediately without proration or deleting existing tenant data."""
    now = timezone.now()
    with transaction.atomic():
        studio = acquire_studio_quota_lock(studio.pk)
        current = get_current_subscription(studio)
        previous_plan = current.plan if current else None
        if current:
            current.status = SubscriptionStatus.CANCELLED
            current.cancellation_date = now
            current.auto_renew = False
            current.save(
                update_fields=[
                    "status",
                    "cancellation_date",
                    "auto_renew",
                    "updated_at",
                ]
            )
        end_date = (
            None
            if plan.price == 0
            else add_billing_cycle(now, plan.billing_cycle)
        )
        subscription = StudioSubscription.objects.create(
            studio=studio,
            plan=plan,
            billing_cycle=plan.billing_cycle,
            status=SubscriptionStatus.ACTIVE,
            start_date=now,
            end_date=end_date,
            auto_renew=False,
        )
        _write_audit(
            studio,
            actor,
            "plan_changed",
            reason,
            subscription,
            previous_end_date=current.end_date if current else None,
            new_end_date=end_date,
            previous_plan=previous_plan,
            new_plan=plan,
        )
        return subscription


def start_studio_trial(studio, plan, actor=None):
    if plan.trial_days < 1:
        raise ValueError("This plan does not offer a trial.")
    if StudioSubscription.objects.filter(
        studio=studio,
        trial_end_date__isnull=False,
    ).exists():
        raise ValueError("This studio has already used a subscription trial.")

    now = timezone.now()
    trial_end = now + timedelta(days=plan.trial_days)
    with transaction.atomic():
        studio = acquire_studio_quota_lock(studio.pk)
        current = get_current_subscription(studio)
        previous_plan = current.plan if current else None
        if current:
            current.status = SubscriptionStatus.CANCELLED
            current.cancellation_date = now
            current.auto_renew = False
            current.save(
                update_fields=["status", "cancellation_date", "auto_renew", "updated_at"]
            )
        subscription = StudioSubscription.objects.create(
            studio=studio,
            plan=plan,
            billing_cycle=plan.billing_cycle,
            status=SubscriptionStatus.TRIALING,
            start_date=now,
            end_date=trial_end,
            trial_end_date=trial_end,
            auto_renew=False,
        )
        _write_audit(
            studio,
            actor,
            "trial_started",
            f"Started {plan.trial_days}-day plan trial.",
            subscription,
            previous_plan=previous_plan,
            new_plan=plan,
            new_end_date=trial_end,
        )
        return subscription


def cancel_studio_subscription(studio, actor, reason):
    now = timezone.now()
    with transaction.atomic():
        studio = acquire_studio_quota_lock(studio.pk)
        subscription = get_current_subscription(studio)
        if not subscription:
            raise ValueError("There is no active subscription to cancel.")
        previous_end_date = subscription.end_date
        previous_plan = subscription.plan
        subscription.cancellation_date = now
        subscription.auto_renew = False
        if settings.SUBSCRIPTION_CANCELLATION_POLICY == "immediate":
            subscription.status = SubscriptionStatus.CANCELLED
            subscription.save(
                update_fields=[
                    "status",
                    "cancellation_date",
                    "auto_renew",
                    "updated_at",
                ]
            )
        elif settings.SUBSCRIPTION_CANCELLATION_POLICY == "end_of_term":
            if subscription.end_date:
                subscription.save(
                    update_fields=["cancellation_date", "auto_renew", "updated_at"]
                )
            else:
                subscription.status = SubscriptionStatus.CANCELLED
                subscription.save(
                    update_fields=[
                        "status",
                        "cancellation_date",
                        "auto_renew",
                        "updated_at",
                    ]
                )
        else:
            raise ValueError("The configured cancellation policy is unsupported.")
        _write_audit(
            studio,
            actor,
            "cancelled",
            reason,
            subscription,
            previous_end_date=previous_end_date,
            new_end_date=(
                now
                if settings.SUBSCRIPTION_CANCELLATION_POLICY == "immediate"
                else previous_end_date
            ),
            previous_plan=previous_plan,
        )
        return subscription


def extend_subscription(subscription, actor, days, reason):
    if days < 1:
        raise ValueError("Extension must be at least one day.")
    with transaction.atomic():
        studio = acquire_studio_quota_lock(subscription.studio_id)
        subscription = StudioSubscription.objects.select_for_update().get(
            pk=subscription.pk,
            studio=studio,
        )
        previous_end_date = subscription.end_date
        now = timezone.now()
        baseline = previous_end_date if previous_end_date and previous_end_date > now else now
        new_end_date = baseline + timedelta(days=days)
        subscription.end_date = new_end_date
        subscription.status = SubscriptionStatus.ACTIVE
        subscription.cancellation_date = None
        subscription.auto_renew = False
        subscription.save(
            update_fields=[
                "end_date",
                "status",
                "cancellation_date",
                "auto_renew",
                "updated_at",
            ]
        )
        _write_audit(
            studio,
            actor,
            "manually_extended",
            reason,
            subscription,
            previous_end_date=previous_end_date,
            new_end_date=new_end_date,
            new_plan=subscription.plan,
        )
        return subscription


def record_payment_failure(
    payment,
    reason="The gateway reported that payment failed.",
    gateway_payment=None,
):
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.status in (PaymentStatus.CREATED, PaymentStatus.PENDING):
            payment.status = PaymentStatus.FAILED
            update_fields = ["status", "updated_at"]
            if gateway_payment:
                payment.gateway_payment_id = gateway_payment.get("id")
                payment.transaction_id = gateway_payment.get("id", "")
                payment.payment_method = str(gateway_payment.get("method", ""))[:40]
                update_fields.extend(
                    ["gateway_payment_id", "transaction_id", "payment_method"]
                )
            payment.save(update_fields=update_fields)
            queue_studio_notification(
                payment.studio,
                "payment_failed",
                f"payment-failed:{payment.pk}",
                "FotoZin payment failed",
                f"Payment for {payment.plan.name if payment.plan else 'your subscription'} "
                f"could not be completed. {reason}",
            )
        return payment


def activate_subscription_from_payment(payment, gateway_payment):
    """Activate once, only after signature and captured-payment checks succeeded."""
    now = timezone.now()
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related(
            "studio",
            "plan",
        ).get(pk=payment.pk)
        studio = acquire_studio_quota_lock(payment.studio_id)
        if payment.status == PaymentStatus.SUCCESS:
            return payment.studio_subscription
        payment.status = PaymentStatus.SUCCESS
        payment.gateway_payment_id = gateway_payment["id"]
        payment.transaction_id = gateway_payment["id"]
        payment.payment_method = str(gateway_payment.get("method", ""))[:40]
        payment.paid_at = now
        payment.save(
            update_fields=[
                "status",
                "gateway_payment_id",
                "transaction_id",
                "payment_method",
                "paid_at",
                "updated_at",
            ]
        )
        current = get_current_subscription(studio)
        previous_plan = current.plan if current else None
        if current:
            current.status = SubscriptionStatus.CANCELLED
            current.cancellation_date = now
            current.auto_renew = False
            current.save(
                update_fields=[
                    "status",
                    "cancellation_date",
                    "auto_renew",
                    "updated_at",
                ]
            )
        subscription = StudioSubscription.objects.create(
            studio=studio,
            plan=payment.plan,
            billing_cycle=payment.plan.billing_cycle,
            status=SubscriptionStatus.ACTIVE,
            start_date=now,
            end_date=add_billing_cycle(now, payment.plan.billing_cycle),
            auto_renew=False,
        )
        payment.studio_subscription = subscription
        payment.save(update_fields=["studio_subscription", "updated_at"])
        _write_audit(
            studio,
            None,
            "payment_activated",
            f"Activated after verified gateway payment {payment.gateway_payment_id}.",
            subscription,
            previous_end_date=current.end_date if current else None,
            new_end_date=subscription.end_date,
            previous_plan=previous_plan,
            new_plan=payment.plan,
        )
        queue_studio_notification(
            studio,
            "payment_success",
            f"payment-success:{payment.pk}",
            "FotoZin payment successful",
            f"Your payment for the {payment.plan.name} plan was verified and the "
            "subscription is now active.",
        )
        return subscription
