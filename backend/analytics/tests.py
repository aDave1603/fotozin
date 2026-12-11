from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import PhotographerStudio, StudioMemberRole, StudioMembership, UserRole
from analytics.models import GalleryVisit, GalleryVisitType, hash_gallery_session
from analytics.services import record_gallery_visit
from events.models import Event, EventStatus
from galleries.models import DownloadLog, MediaType, Photo
from subscriptions.models import Payment, PaymentStatus, StudioSubscription, SubscriptionPlan


User = get_user_model()


class Phase11AnalyticsTests(APITestCase):
    def setUp(self):
        self.owner = self.create_user("analytics-owner@example.com")
        self.other_owner = self.create_user("analytics-other@example.com")
        self.member = self.create_user("analytics-member@example.com")
        self.admin = self.create_user(
            "analytics-admin@example.com",
            role=UserRole.SUPER_ADMIN,
        )
        self.admin.is_staff = True
        self.admin.is_superuser = True
        self.admin.save(update_fields=["is_staff", "is_superuser"])
        self.studio = PhotographerStudio.objects.create(
            owner=self.owner,
            name="Analytics Studio",
        )
        self.other_studio = PhotographerStudio.objects.create(
            owner=self.other_owner,
            name="Other Analytics Studio",
        )
        StudioMembership.objects.create(
            studio=self.studio,
            user=self.member,
            member_role=StudioMemberRole.EDITOR,
        )
        self.event = Event.objects.create(
            studio=self.studio,
            created_by=self.owner,
            title="Analytics Wedding",
            event_type="wedding",
            event_date=date.today(),
            status=EventStatus.PUBLISHED,
        )
        self.other_event = Event.objects.create(
            studio=self.other_studio,
            created_by=self.other_owner,
            title="Other Event",
        )

    def create_user(self, email, role=UserRole.PHOTOGRAPHER):
        return User.objects.create_user(
            email=email,
            password="SecurePass!234",
            first_name=email.split("@")[0],
            role=role,
        )

    def test_super_admin_overview_uses_verified_payment_revenue_only(self):
        plan = SubscriptionPlan.objects.get(slug="free")
        subscription = StudioSubscription.objects.get(
            studio=self.studio,
            status__in=["active", "trialing"],
        )
        Payment.objects.create(
            studio=self.studio,
            studio_subscription=subscription,
            plan=plan,
            amount=Decimal("125.50"),
            currency="INR",
            status=PaymentStatus.SUCCESS,
            paid_at=timezone.now(),
        )
        Payment.objects.create(
            studio=self.studio,
            studio_subscription=subscription,
            plan=plan,
            amount=Decimal("500.00"),
            currency="INR",
            status=PaymentStatus.FAILED,
        )

        self.client.force_authenticate(self.admin)
        response = self.client.get(reverse("analytics:admin-overview"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["platform"]["total_studios"], 2)
        self.assertEqual(response.data["payments"]["successful"], 1)
        self.assertEqual(response.data["payments"]["failed"], 1)
        self.assertEqual(
            Decimal(str(response.data["payments"]["collected_revenue"])),
            Decimal("125.50"),
        )

    def test_photographer_overview_is_scoped_to_selected_studio(self):
        Photo.objects.create(
            studio=self.studio,
            event=self.event,
            uploaded_by=self.owner,
            original_filename="tenant-photo.jpg",
            file_size_bytes=1024,
            media_type=MediaType.IMAGE,
            is_published=True,
        )
        Photo.objects.create(
            studio=self.other_studio,
            event=self.other_event,
            uploaded_by=self.other_owner,
            original_filename="foreign-photo.jpg",
            file_size_bytes=2048,
            media_type=MediaType.IMAGE,
        )

        self.client.force_authenticate(self.member)
        response = self.client.get(
            reverse("analytics:studio-overview"),
            {"studio_id": str(self.studio.pk)},
        )
        foreign = self.client.get(
            reverse("analytics:studio-overview"),
            {"studio_id": str(self.other_studio.pk)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["studio"]["id"], str(self.studio.pk))
        self.assertEqual(response.data["media"]["photos"], 1)
        self.assertEqual(foreign.status_code, status.HTTP_404_NOT_FOUND)

    def test_event_analytics_are_tenant_and_event_scoped(self):
        Photo.objects.create(
            studio=self.studio,
            event=self.event,
            uploaded_by=self.owner,
            original_filename="event-photo.jpg",
            file_size_bytes=1024,
            media_type=MediaType.IMAGE,
            is_published=True,
        )
        DownloadLog.objects.create(
            studio=self.studio,
            event=self.event,
            photo=Photo.objects.get(event=self.event),
            guest_session_token="guest-session",
        )

        self.client.force_authenticate(self.owner)
        response = self.client.get(
            reverse("analytics:event-analytics", args=[self.event.pk]),
        )
        self.client.force_authenticate(self.other_owner)
        foreign = self.client.get(
            reverse("analytics:event-analytics", args=[self.event.pk]),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["event"]["name"], self.event.title)
        self.assertEqual(response.data["media"]["total_photos"], 1)
        self.assertEqual(response.data["gallery"]["photo_downloads"], 1)
        self.assertEqual(foreign.status_code, status.HTTP_404_NOT_FOUND)

    def test_gallery_visit_deduplicates_refreshes_but_tracks_unique_sessions(self):
        first = record_gallery_visit(
            self.event,
            "session-a",
        )
        duplicate = record_gallery_visit(
            self.event,
            "session-a",
        )
        second = record_gallery_visit(
            self.event,
            "session-b",
        )

        self.assertIsNotNone(first)
        self.assertIsNone(duplicate)
        self.assertIsNotNone(second)
        visits = GalleryVisit.objects.filter(event=self.event)
        self.assertEqual(visits.count(), 2)
        self.assertEqual(visits.values("session_hash").distinct().count(), 2)
        self.assertEqual(visits.first().access_type, GalleryVisitType.DIRECT)
        self.assertEqual(
            visits.filter(session_hash=hash_gallery_session("session-a")).count(),
            1,
        )

    def test_super_admin_studio_list_supports_search_status_and_pagination(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(
            reverse("analytics:admin-studios"),
            {"search": "Analytics", "status": "active", "page": 1},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(response.data["count"], 1)
        self.assertIn("Analytics Studio", [
            item["name"] for item in response.data["results"]
        ])

    def test_super_admin_photographer_list_includes_account_and_studio_details(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(
            reverse("analytics:admin-photographers"),
            {"search": "analytics-member@example.com", "status": "active"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        photographer = response.data["results"][0]
        self.assertEqual(photographer["email"], self.member.email)
        self.assertEqual(photographer["full_name"], self.member.get_full_name())
        self.assertEqual(photographer["phone"], self.member.phone)
        self.assertTrue(photographer["is_active"])
        self.assertFalse(photographer["is_verified"])
        self.assertEqual(len(photographer["studios"]), 1)
        membership = photographer["studios"][0]
        self.assertEqual(membership["id"], str(self.studio.pk))
        self.assertEqual(membership["name"], self.studio.name)
        self.assertEqual(membership["role"], StudioMemberRole.EDITOR)
        self.assertTrue(membership["membership_active"])
        self.assertIn("joined_at", membership)

    def test_photographer_list_is_super_admin_only(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(reverse("analytics:admin-photographers"))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_studio_toggle_is_confirmed_by_api_boolean(self):
        self.client.force_authenticate(self.admin)
        deactivated = self.client.patch(
            reverse("analytics:admin-studio-detail", args=[self.studio.pk]),
            {"is_active": False},
            format="json",
        )
        invalid = self.client.patch(
            reverse("analytics:admin-studio-detail", args=[self.studio.pk]),
            {"is_active": "false"},
            format="json",
        )

        self.assertEqual(deactivated.status_code, status.HTTP_200_OK)
        self.assertFalse(deactivated.data["is_active"])
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)
