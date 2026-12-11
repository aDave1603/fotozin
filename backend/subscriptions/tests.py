import hashlib
import hmac
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import (
    PhotographerStudio,
    StudioMemberRole,
    StudioMembership,
    UserRole,
)
from events.models import Event
from subscriptions.models import (
    GatewayWebhookEvent,
    Payment,
    PaymentStatus,
    StudioSubscription,
    SubscriptionPlan,
    SubscriptionStatus,
)


User = get_user_model()


class SubscriptionAPITests(APITestCase):
    def setUp(self):
        self.owner = self.create_user("billing-owner@example.com")
        self.other_owner = self.create_user("billing-other@example.com")
        self.admin = self.create_user(
            "billing-admin@example.com",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
        )
        self.studio = PhotographerStudio.objects.create(
            owner=self.owner,
            name="Billing Studio",
        )
        self.other_studio = PhotographerStudio.objects.create(
            owner=self.other_owner,
            name="Other Billing Studio",
        )
        self.free_plan = SubscriptionPlan.objects.get(slug="free")
        self.paid_plan = SubscriptionPlan.objects.create(
            name="Billing Pro Monthly",
            slug="billing-pro-monthly",
            price=Decimal("79.00"),
            currency="INR",
            billing_cycle="monthly",
            max_events=20,
            storage_limit_gb=5,
            max_photos=1000,
            ai_face_processing_limit=100,
            max_photographers=5,
        )

    def create_user(self, email, **extra_fields):
        return User.objects.create_user(
            email=email,
            password="SecurePass!234",
            first_name=email.split("@")[0],
            **extra_fields,
        )

    def test_owner_reads_studio_subscription_and_unrelated_studio_is_hidden(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(reverse("subscriptions:studio-billing"))
        foreign = self.client.get(
            reverse("subscriptions:studio-billing"),
            {"studio_id": str(self.other_studio.pk)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["studio"]["id"], str(self.studio.pk))
        self.assertEqual(response.data["subscription"]["plan"]["slug"], "free")
        self.assertEqual(foreign.status_code, status.HTTP_404_NOT_FOUND)

    def test_super_admin_can_view_another_studios_billing(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(
            reverse("subscriptions:studio-billing"),
            {"studio_id": str(self.other_studio.pk)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["studio"]["id"], str(self.other_studio.pk))

    def test_cancellation_keeps_studio_events_and_records_an_audit(self):
        event = Event.objects.create(studio=self.studio, title="Keep This Event")
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse("subscriptions:studio-cancel"),
            {"reason": "Closing this studio account"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], SubscriptionStatus.CANCELLED)
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())
        self.assertFalse(response.data["auto_renew"])

    @override_settings(SUBSCRIPTION_CANCELLATION_POLICY="end_of_term")
    def test_end_of_term_cancellation_disables_renewal_but_keeps_access(self):
        subscription = StudioSubscription.objects.get(
            studio=self.studio,
            status=SubscriptionStatus.ACTIVE,
        )
        subscription.end_date = timezone.now() + timedelta(days=30)
        subscription.save(update_fields=["end_date", "updated_at"])
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse("subscriptions:studio-cancel"),
            {"reason": "Do not renew this plan"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], SubscriptionStatus.ACTIVE)
        self.assertFalse(response.data["auto_renew"])
        self.assertIsNotNone(response.data["cancellation_date"])

    def test_event_limit_is_enforced_by_the_create_api(self):
        self.free_plan.max_events = 1
        self.free_plan.save(update_fields=["max_events", "updated_at"])
        self.client.force_authenticate(self.owner)
        url = reverse("events:event-list")
        data = {
            "studio_id": str(self.studio.pk),
            "title": "First Event",
            "event_type": "wedding",
            "event_date": date.today().isoformat(),
        }

        first = self.client.post(url, data, format="json")
        second = self.client.post(
            url,
            {**data, "title": "Second Event"},
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Event.objects.filter(studio=self.studio).count(), 1)

    def test_photographer_limit_is_enforced_by_membership_api(self):
        self.free_plan.max_photographers = 1
        self.free_plan.save(update_fields=["max_photographers", "updated_at"])
        additional_user = self.create_user("billing-member@example.com")
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse("studios:studio-members", args=[self.studio.pk]),
            {
                "user": str(additional_user.pk),
                "member_role": StudioMemberRole.PHOTOGRAPHER,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(
            StudioMembership.objects.filter(
                studio=self.studio,
                user=additional_user,
                is_active=True,
            ).exists()
        )

    @override_settings(
        RAZORPAY_KEY_ID="",
        RAZORPAY_KEY_SECRET="",
        RAZORPAY_WEBHOOK_SECRET="",
    )
    def test_paid_plan_without_gateway_credentials_does_not_activate(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("subscriptions:studio-plan-change"),
            {"plan_id": str(self.paid_plan.pk)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(
            StudioSubscription.objects.filter(
                studio=self.studio,
                status=SubscriptionStatus.ACTIVE,
            ).count(),
            1,
        )
        payment = Payment.objects.get(studio=self.studio, plan=self.paid_plan)
        self.assertEqual(payment.status, PaymentStatus.FAILED)
        self.assertIsNone(payment.studio_subscription_id)

    @override_settings(
        RAZORPAY_KEY_ID="rzp_test_id",
        RAZORPAY_KEY_SECRET="test-secret",
        RAZORPAY_WEBHOOK_SECRET="test-webhook-secret",
    )
    @patch(
        "subscriptions.views.create_order",
        return_value={
            "id": "order_pending_billing",
            "amount": 7900,
            "currency": "INR",
        },
    )
    def test_repeated_plan_selection_reuses_pending_gateway_order(self, create_order):
        self.client.force_authenticate(self.owner)
        url = reverse("subscriptions:studio-plan-change")
        payload = {"plan_id": str(self.paid_plan.pk)}

        first = self.client.post(url, payload, format="json")
        second = self.client.post(url, payload, format="json")

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data["payment"]["id"], second.data["payment"]["id"])
        self.assertEqual(Payment.objects.filter(studio=self.studio).count(), 1)
        create_order.assert_called_once()

    def test_only_super_admin_can_create_plans(self):
        url = reverse("subscriptions:plan-list")
        payload = {
            "name": "Admin Created",
            "slug": "admin-created",
            "price": "49.00",
            "currency": "INR",
            "billing_cycle": "monthly",
            "max_events": 3,
            "storage_limit_gb": 1,
            "max_photos": 40,
            "ai_face_processing_limit": 0,
            "max_photographers": 1,
            "trial_days": 0,
            "features": {},
            "is_active": True,
        }
        self.client.force_authenticate(self.owner)
        denied = self.client.post(url, payload, format="json")
        self.client.force_authenticate(self.admin)
        unlimited = self.client.post(
            url,
            {**payload, "ai_face_processing_limit": None},
            format="json",
        )
        created = self.client.post(url, payload, format="json")

        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(unlimited.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ai_face_processing_limit", unlimited.data)
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["slug"], "admin-created")
        self.assertEqual(created.data["ai_face_processing_limit"], 0)

    @override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret")
    def test_verified_webhook_is_idempotent_and_activates_once(self):
        payment = Payment.objects.create(
            studio=self.studio,
            plan=self.paid_plan,
            amount=self.paid_plan.price,
            currency="INR",
            payment_gateway="razorpay",
            gateway_order_id="order_test_billing",
            status=PaymentStatus.PENDING,
        )
        payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_test_billing",
                        "order_id": payment.gateway_order_id,
                        "status": "captured",
                        "amount": 7900,
                        "currency": "INR",
                        "method": "card",
                    }
                }
            },
        }
        raw_body = json.dumps(payload, separators=(",", ":")).encode()
        signature = hmac.new(
            b"test-webhook-secret",
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        url = reverse("subscriptions:razorpay-webhook")

        first = self.client.generic(
            "POST",
            url,
            raw_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature,
            HTTP_X_RAZORPAY_EVENT_ID="evt_test_billing",
        )
        duplicate = self.client.generic(
            "POST",
            url,
            raw_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature,
            HTTP_X_RAZORPAY_EVENT_ID="evt_test_billing",
        )

        payment.refresh_from_db()
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(duplicate.status_code, status.HTTP_200_OK)
        self.assertEqual(duplicate.data["status"], "duplicate")
        self.assertEqual(payment.status, PaymentStatus.SUCCESS)
        self.assertEqual(payment.gateway_payment_id, "pay_test_billing")
        self.assertEqual(
            StudioSubscription.objects.filter(
                studio=self.studio,
                status=SubscriptionStatus.ACTIVE,
                plan=self.paid_plan,
            ).count(),
            1,
        )
        self.assertEqual(GatewayWebhookEvent.objects.count(), 1)

    @override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret")
    def test_failed_webhook_records_failure_without_changing_subscription(self):
        payment = Payment.objects.create(
            studio=self.studio,
            plan=self.paid_plan,
            amount=self.paid_plan.price,
            currency="INR",
            payment_gateway="razorpay",
            gateway_order_id="order_failed_billing",
            status=PaymentStatus.PENDING,
        )
        payload = {
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_failed_billing",
                        "order_id": payment.gateway_order_id,
                        "status": "failed",
                        "amount": 7900,
                        "currency": "INR",
                        "error_description": "Test payment declined",
                    }
                }
            },
        }
        raw_body = json.dumps(payload, separators=(",", ":")).encode()
        signature = hmac.new(
            b"test-webhook-secret",
            raw_body,
            hashlib.sha256,
        ).hexdigest()

        response = self.client.generic(
            "POST",
            reverse("subscriptions:razorpay-webhook"),
            raw_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature,
            HTTP_X_RAZORPAY_EVENT_ID="evt_failed_billing",
        )

        payment.refresh_from_db()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(payment.status, PaymentStatus.FAILED)
        self.assertEqual(payment.gateway_payment_id, "pay_failed_billing")
        self.assertEqual(
            StudioSubscription.objects.filter(
                studio=self.studio,
                status=SubscriptionStatus.ACTIVE,
            ).count(),
            1,
        )
