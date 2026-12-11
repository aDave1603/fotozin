import hashlib
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import PhotographerStudio, StudioMemberRole
from common.permissions import accessible_studios, has_active_studio_membership, is_super_admin
from subscriptions.models import (
    GatewayWebhookEvent,
    Payment,
    PaymentStatus,
    StudioSubscription,
    SubscriptionPlan,
    SubscriptionStatus,
)
from subscriptions.razorpay import (
    GatewayConfigurationError,
    GatewayUnavailableError,
    create_order,
    fetch_payment,
    is_gateway_configured,
    verify_checkout_signature,
    verify_webhook_signature,
)
from subscriptions.serializers import (
    PaymentSerializer,
    StudioSubscriptionSerializer,
    SubscriptionPlanSerializer,
)
from subscriptions.services import (
    activate_subscription_from_payment,
    cancel_studio_subscription,
    extend_subscription,
    get_current_subscription,
    get_latest_subscription,
    record_payment_failure,
    replace_studio_subscription,
    start_studio_trial,
)
from subscriptions.usage import (
    acquire_studio_quota_lock,
    usage_snapshot,
)


STUDIO_MANAGERS = (StudioMemberRole.OWNER, StudioMemberRole.MANAGER)


class PendingGatewayPayment(Exception):
    """A studio already has a payment attempt that must be completed or failed."""


def _amount_matches(gateway_amount, amount):
    try:
        parsed_amount = Decimal(str(gateway_amount))
        return (
            parsed_amount.is_finite()
            and parsed_amount == parsed_amount.to_integral_value()
            and int(parsed_amount) == int(amount * 100)
        )
    except (InvalidOperation, TypeError, ValueError):
        return False


def _studio_for_request(request, manage=False):
    studio_id = request.query_params.get("studio_id") or request.data.get("studio_id")
    studios = accessible_studios(request.user).filter(is_active=True)
    if studio_id:
        try:
            studio = studios.get(pk=studio_id)
        except (PhotographerStudio.DoesNotExist, ValueError) as exc:
            raise Http404 from exc
    elif is_super_admin(request.user):
        studio = studios.order_by("name").first()
        if studio is None:
            raise Http404
    else:
        studio = request.user.studio
        if studio is None or not studios.filter(pk=studio.pk).exists():
            studio = studios.order_by("name").first()
        if studio is None:
            raise Http404

    if not is_super_admin(request.user):
        roles = STUDIO_MANAGERS if manage else None
        if not has_active_studio_membership(request.user, studio, roles=roles):
            raise Http404
    return studio


def _plan_for_checkout(plan_id):
    try:
        return SubscriptionPlan.objects.get(pk=plan_id, is_active=True)
    except (SubscriptionPlan.DoesNotExist, ValueError) as exc:
        raise ValidationError({"plan_id": "Choose an active subscription plan."}) from exc


def _create_gateway_order(studio, plan):
    if plan.price <= 0:
        raise ValidationError({"plan_id": "Free plans do not require a payment order."})
    with transaction.atomic():
        studio = acquire_studio_quota_lock(studio.pk)
        pending_payment = (
            Payment.objects.select_for_update()
            .filter(
                studio=studio,
                status__in=[PaymentStatus.CREATED, PaymentStatus.PENDING],
            )
            .order_by("-created_at")
            .first()
        )
        if pending_payment:
            if pending_payment.plan_id == plan.pk and pending_payment.gateway_order_id:
                return pending_payment, {
                    "id": pending_payment.gateway_order_id,
                    "amount": int(pending_payment.amount * 100),
                    "currency": pending_payment.currency,
                }
            raise PendingGatewayPayment(
                "A payment attempt is already pending for this studio. "
                "Complete it or wait for the gateway to report its final status."
            )
        payment = Payment.objects.create(
            studio=studio,
            plan=plan,
            amount=plan.price,
            currency=plan.currency,
            payment_gateway="razorpay",
            status=PaymentStatus.PENDING,
        )
    try:
        order = create_order(payment)
    except GatewayConfigurationError as exc:
        payment.status = PaymentStatus.FAILED
        payment.save(update_fields=["status", "updated_at"])
        raise ValidationError({"detail": str(exc)}) from exc
    except GatewayUnavailableError as exc:
        payment.status = PaymentStatus.FAILED
        payment.save(update_fields=["status", "updated_at"])
        raise ValidationError({"detail": str(exc)}) from exc

    if (
        not order.get("id")
        or not _amount_matches(order.get("amount"), payment.amount)
        or order.get("currency") != payment.currency
    ):
        payment.status = PaymentStatus.FAILED
        payment.save(update_fields=["status", "updated_at"])
        raise ValidationError(
            {"detail": "The gateway returned an invalid order. No subscription was activated."}
        )
    payment.gateway_order_id = order["id"]
    payment.save(update_fields=["gateway_order_id", "updated_at"])
    return payment, order


class SubscriptionPlanListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        plans = SubscriptionPlan.objects.all()
        if not is_super_admin(request.user):
            plans = plans.filter(is_active=True)
        plans = plans.annotate(
            subscribed_studios=Count(
                "subscriptions__studio_id",
                filter=Q(
                    subscriptions__status__in=[
                        SubscriptionStatus.TRIALING,
                        SubscriptionStatus.ACTIVE,
                        SubscriptionStatus.PAST_DUE,
                    ]
                ),
                distinct=True,
            )
        )
        return Response(SubscriptionPlanSerializer(plans, many=True).data)

    def post(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Only Super Admin can manage subscription plans.")
        serializer = SubscriptionPlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            SubscriptionPlanSerializer(serializer.save()).data,
            status=status.HTTP_201_CREATED,
        )


class SubscriptionPlanDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, plan_id):
        try:
            return SubscriptionPlan.objects.get(pk=plan_id)
        except (SubscriptionPlan.DoesNotExist, ValueError) as exc:
            raise Http404 from exc

    def get(self, request, plan_id):
        plan = self.get_object(plan_id)
        if not plan.is_active and not is_super_admin(request.user):
            raise Http404
        return Response(SubscriptionPlanSerializer(plan).data)

    def put(self, request, plan_id):
        return self._update(request, plan_id, partial=False)

    def patch(self, request, plan_id):
        return self._update(request, plan_id, partial=True)

    def _update(self, request, plan_id, partial):
        if not is_super_admin(request.user):
            raise PermissionDenied("Only Super Admin can manage subscription plans.")
        plan = self.get_object(plan_id)
        serializer = SubscriptionPlanSerializer(plan, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        return Response(SubscriptionPlanSerializer(serializer.save()).data)

    def delete(self, request, plan_id):
        if not is_super_admin(request.user):
            raise PermissionDenied("Only Super Admin can manage subscription plans.")
        plan = self.get_object(plan_id)
        plan.is_active = False
        plan.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class StudioBillingView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        studio = _studio_for_request(request)
        subscription = get_current_subscription(studio) or get_latest_subscription(studio)
        usage = usage_snapshot(studio, subscription)
        return Response(
            {
                "studio": {
                    "id": str(studio.pk),
                    "name": studio.name,
                },
                "subscription": (
                    StudioSubscriptionSerializer(subscription).data
                    if subscription
                    else None
                ),
                "usage": {
                    key: value
                    for key, value in usage.items()
                    if key not in ("subscription", "plan")
                },
                "payment_gateway_configured": is_gateway_configured(),
                "can_manage": is_super_admin(request.user)
                or has_active_studio_membership(
                    request.user,
                    studio,
                    roles=STUDIO_MANAGERS,
                ),
                "plan_change_policy": settings.SUBSCRIPTION_PLAN_CHANGE_POLICY,
                "cancellation_policy": settings.SUBSCRIPTION_CANCELLATION_POLICY,
            }
        )


class StudioPlanChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        studio = _studio_for_request(request, manage=True)
        plan = _plan_for_checkout(request.data.get("plan_id"))
        if plan.price == 0:
            try:
                subscription = replace_studio_subscription(
                    studio,
                    plan,
                    actor=request.user,
                    reason="Free plan selected by studio owner.",
                )
            except IntegrityError as exc:
                raise ValidationError(
                    {"detail": "The subscription could not be changed. Please retry."}
                ) from exc
            return Response(
                {
                    "subscription": StudioSubscriptionSerializer(subscription).data,
                    "payment_required": False,
                }
            )
        try:
            payment, order = _create_gateway_order(studio, plan)
        except PendingGatewayPayment as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except ValidationError as exc:
            return Response(exc.detail, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(
            {
                "payment_required": True,
                "payment": PaymentSerializer(payment).data,
                "order": {
                    "id": order.get("id"),
                    "amount": order.get("amount"),
                    "currency": order.get("currency"),
                    "key_id": settings.RAZORPAY_KEY_ID,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class StudioTrialView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        studio = _studio_for_request(request, manage=True)
        plan = _plan_for_checkout(request.data.get("plan_id"))
        try:
            subscription = start_studio_trial(studio, plan, actor=request.user)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        return Response(StudioSubscriptionSerializer(subscription).data, status=201)


class StudioCancelSubscriptionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        studio = _studio_for_request(request, manage=True)
        reason = str(request.data.get("reason", "")).strip()
        if len(reason) < 5:
            raise ValidationError({"reason": "Please provide a brief cancellation reason."})
        try:
            subscription = cancel_studio_subscription(studio, request.user, reason)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        return Response(StudioSubscriptionSerializer(subscription).data)


class StudioPaymentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        studio = _studio_for_request(request)
        payments = Payment.objects.filter(studio=studio).select_related(
            "plan", "studio_subscription"
        )
        return Response(PaymentSerializer(payments, many=True).data)


class VerifyStudioPaymentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        studio = _studio_for_request(request, manage=True)
        payment_id = request.data.get("payment_id")
        try:
            payment = Payment.objects.get(pk=payment_id, studio=studio)
        except (Payment.DoesNotExist, ValueError) as exc:
            raise Http404 from exc
        order_id = str(request.data.get("razorpay_order_id", ""))
        gateway_payment_id = str(request.data.get("razorpay_payment_id", ""))
        signature = request.data.get("razorpay_signature", "")
        if payment.status == PaymentStatus.SUCCESS:
            return Response({"status": payment.status})
        if not payment.gateway_order_id or order_id != payment.gateway_order_id:
            raise ValidationError({"detail": "Payment order does not match this studio."})
        try:
            signature_valid = verify_checkout_signature(
                order_id, gateway_payment_id, signature
            )
        except GatewayConfigurationError as exc:
            return Response({"detail": str(exc)}, status=503)
        if not signature_valid:
            raise ValidationError({"detail": "Payment signature is invalid."})
        try:
            gateway_payment = fetch_payment(gateway_payment_id)
        except (GatewayConfigurationError, GatewayUnavailableError) as exc:
            return Response({"detail": str(exc)}, status=503)
        if (
            gateway_payment.get("id") != gateway_payment_id
            or gateway_payment.get("order_id") != order_id
            or gateway_payment.get("status") != "captured"
            or gateway_payment.get("currency") != payment.currency
            or not _amount_matches(gateway_payment.get("amount"), payment.amount)
        ):
            raise ValidationError(
                {"detail": "The gateway has not confirmed this payment as captured."}
            )
        subscription = activate_subscription_from_payment(payment, gateway_payment)
        return Response(
            {
                "status": PaymentStatus.SUCCESS,
                "subscription": (
                    StudioSubscriptionSerializer(subscription).data
                    if subscription
                    else None
                ),
            }
        )


class SuperAdminBillingOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        subscriptions = StudioSubscription.objects.all()
        payments = Payment.objects.all()
        return Response(
            {
                "total_studios": PhotographerStudio.objects.count(),
                "active_subscriptions": subscriptions.filter(
                    status=SubscriptionStatus.ACTIVE
                ).count(),
                "trial_subscriptions": subscriptions.filter(
                    status=SubscriptionStatus.TRIALING
                ).count(),
                "expired_subscriptions": subscriptions.filter(
                    status=SubscriptionStatus.EXPIRED
                ).count(),
                "cancelled_subscriptions": subscriptions.filter(
                    status=SubscriptionStatus.CANCELLED
                ).count(),
                "past_due_subscriptions": subscriptions.filter(
                    status=SubscriptionStatus.PAST_DUE
                ).count(),
                "successful_payments": payments.filter(
                    status=PaymentStatus.SUCCESS
                ).aggregate(total=Sum("amount"), count=Count("id")),
                "failed_payments": payments.filter(
                    status=PaymentStatus.FAILED
                ).count(),
            }
        )


class SuperAdminSubscriptionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        subscriptions = StudioSubscription.objects.select_related("studio", "plan")
        if request.query_params.get("status"):
            subscriptions = subscriptions.filter(status=request.query_params["status"])
        if request.query_params.get("plan"):
            subscriptions = subscriptions.filter(plan_id=request.query_params["plan"])
        data = StudioSubscriptionSerializer(subscriptions, many=True).data
        for item, subscription in zip(data, subscriptions):
            item["studio_name"] = subscription.studio.name
            item["usage"] = {
                key: value
                for key, value in usage_snapshot(
                    subscription.studio, subscription
                ).items()
                if key not in ("subscription", "plan")
            }
        return Response(data)


class SuperAdminPaymentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        payments = Payment.objects.select_related("studio", "plan").all()
        if request.query_params.get("status"):
            payments = payments.filter(status=request.query_params["status"])
        if request.query_params.get("studio"):
            payments = payments.filter(studio_id=request.query_params["studio"])
        data = PaymentSerializer(payments, many=True).data
        for item, payment in zip(data, payments):
            item["studio_name"] = payment.studio.name
        return Response(data)


class SuperAdminExtendSubscriptionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, subscription_id):
        if not is_super_admin(request.user):
            raise PermissionDenied("Super Admin privileges are required.")
        try:
            subscription = StudioSubscription.objects.get(pk=subscription_id)
        except (StudioSubscription.DoesNotExist, ValueError) as exc:
            raise Http404 from exc
        try:
            days = int(request.data.get("days", 0))
        except (TypeError, ValueError) as exc:
            raise ValidationError({"days": "Enter a whole number of days."}) from exc
        reason = str(request.data.get("reason", "")).strip()
        if len(reason) < 5:
            raise ValidationError({"reason": "A reason is required for the audit record."})
        try:
            updated = extend_subscription(subscription, request.user, days, reason)
        except ValueError as exc:
            raise ValidationError({"days": str(exc)}) from exc
        return Response(StudioSubscriptionSerializer(updated).data)


@method_decorator(csrf_exempt, name="dispatch")
class RazorpayWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        raw_body = request.body
        signature = request.headers.get("X-Razorpay-Signature", "")
        event_id = request.headers.get("X-Razorpay-Event-Id", "")
        if not event_id or len(event_id) > 200:
            return Response({"detail": "Webhook event ID is required."}, status=400)
        try:
            valid = verify_webhook_signature(raw_body, signature)
        except GatewayConfigurationError as exc:
            return Response({"detail": str(exc)}, status=503)
        if not valid:
            return Response({"detail": "Webhook signature is invalid."}, status=400)
        try:
            payload = json.loads(raw_body)
        except (TypeError, ValueError):
            return Response({"detail": "Webhook body is not valid JSON."}, status=400)

        if not isinstance(payload, dict):
            return Response({"detail": "Webhook body must be a JSON object."}, status=400)
        event_type = str(payload.get("event", ""))
        event_payload = payload.get("payload")
        payment_payload = (
            event_payload.get("payment") if isinstance(event_payload, dict) else None
        )
        entity = (
            payment_payload.get("entity")
            if isinstance(payment_payload, dict)
            else None
        )
        if not isinstance(entity, dict):
            return Response({"detail": "Webhook has no payment entity."}, status=400)
        order_id = entity.get("order_id")
        if not order_id:
            return Response({"detail": "Webhook has no payment order ID."}, status=400)
        payment = Payment.objects.filter(
            gateway_order_id=order_id,
            payment_gateway="razorpay",
        ).first()
        if payment is None:
            return Response({"detail": "Payment order is not recognized."}, status=404)
        if event_type in ("payment.captured", "order.paid") and (
            entity.get("status") not in ("captured", None)
            or entity.get("currency") != payment.currency
            or not _amount_matches(entity.get("amount"), payment.amount)
            or not entity.get("id")
        ):
            return Response(
                {"detail": "Captured payment does not match the order."},
                status=400,
            )

        with transaction.atomic():
            webhook_event, created = GatewayWebhookEvent.objects.get_or_create(
                event_id=event_id,
                defaults={
                    "event_type": event_type,
                    "payload_sha256": hashlib.sha256(raw_body).hexdigest(),
                },
            )
            if not created:
                return Response({"status": "duplicate"})
            if event_type in ("payment.captured", "order.paid"):
                activate_subscription_from_payment(
                    payment,
                    {
                        "id": entity["id"],
                        "method": entity.get("method", ""),
                    },
                )
            elif event_type == "payment.failed":
                record_payment_failure(
                    payment,
                    entity.get("error_description")
                    or "The gateway reported that payment failed.",
                    gateway_payment=entity,
                )
            webhook_event.processed_at = timezone.now()
            webhook_event.save(update_fields=["processed_at", "updated_at"])
        return Response({"status": "processed"})
