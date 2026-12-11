import io
import tempfile

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import PhotographerStudio, StudioMemberRole, StudioMembership, UserRole
from events.models import Event, EventAccessType, EventSettings, EventStatus
from subscriptions.models import SubscriptionPlan

User = get_user_model()


class EventAPITests(APITestCase):
    def setUp(self):
        self.owner = self.create_user("event-owner@example.com")
        self.other_owner = self.create_user("event-other@example.com")
        self.editor = self.create_user("event-editor@example.com")
        self.studio = PhotographerStudio.objects.create(
            owner=self.owner,
            name="Moments Photography",
        )
        self.other_studio = PhotographerStudio.objects.create(
            owner=self.other_owner,
            name="Royal Photography",
        )
        StudioMembership.objects.create(
            studio=self.studio,
            user=self.editor,
            member_role=StudioMemberRole.EDITOR,
        )
        self.list_url = reverse("events:event-list")
        self.event = Event.objects.create(
            studio=self.studio,
            created_by=self.owner,
            title="Rahul and Priya Wedding",
            event_type="wedding",
        )
        self.detail_url = reverse("events:event-detail", args=[self.event.pk])
        self.settings_url = reverse("events:event-settings", args=[self.event.pk])
        self.public_url = reverse(
            "events:event-public-access",
            args=[self.event.public_token],
        )

    def create_user(self, email, role=UserRole.PHOTOGRAPHER):
        return User.objects.create_user(
            email=email,
            password="SecurePass!234",
            first_name=email.split("@")[0],
            role=role,
        )

    def publish_event(self):
        self.client.force_authenticate(self.owner)
        return self.client.post(
            reverse("events:event-publish", args=[self.event.pk])
        )

    def test_create_event_generates_slug_token_and_default_settings(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            self.list_url,
            {
                "studio_id": str(self.studio.pk),
                "title": "Aarav Birthday",
                "event_type": "birthday",
                "event_date": "2027-01-15",
                "location": "Austin",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            getattr(response, "data", response.content),
        )
        event = Event.objects.get(pk=response.data["id"])
        self.assertEqual(event.slug, "aarav-birthday")
        self.assertGreaterEqual(len(event.public_token), 32)
        self.assertEqual(event.created_by, self.owner)
        self.assertEqual(event.status, EventStatus.DRAFT)
        self.assertTrue(EventSettings.objects.filter(event=event).exists())
        self.assertNotIn("password_hash", response.data["settings"])

    def test_studio_scope_is_enforced_for_lists_details_and_creation(self):
        Event.objects.create(studio=self.other_studio, title="Private Event")
        self.client.force_authenticate(self.owner)

        listing = self.client.get(self.list_url)
        foreign_create = self.client.post(
            self.list_url,
            {
                "studio_id": str(self.other_studio.pk),
                "title": "Should not be created",
            },
            format="json",
        )
        self.client.force_authenticate(self.other_owner)
        foreign_detail = self.client.get(self.detail_url)

        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listing.data), 1)
        self.assertEqual(foreign_create.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(foreign_detail.status_code, status.HTTP_404_NOT_FOUND)

    def test_filters_search_event_type_and_status(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(
            self.list_url,
            {
                "studio": str(self.studio.pk),
                "search": "Rahul",
                "event_type": "wedding",
                "status": "draft",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in response.data], [str(self.event.pk)])

    def test_invalid_event_date_and_duplicate_slug_are_rejected(self):
        self.client.force_authenticate(self.owner)
        invalid_date = self.client.post(
            self.list_url,
            {
                "studio_id": str(self.studio.pk),
                "title": "Invalid Date",
                "event_date": "not-a-date",
            },
            format="json",
        )
        duplicate_slug = self.client.post(
            self.list_url,
            {
                "studio_id": str(self.studio.pk),
                "title": "Different title",
                "slug": self.event.slug,
            },
            format="json",
        )

        self.assertEqual(invalid_date.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(duplicate_slug.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cover_image_upload_is_saved(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="blue").save(image_buffer, format="PNG")
        cover = image_buffer.getvalue()
        self.client.force_authenticate(self.owner)
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    self.list_url,
                    {
                        "studio_id": str(self.studio.pk),
                        "title": "Cover Upload",
                        "cover_image": SimpleUploadedFile(
                            "cover.png",
                            cover,
                            content_type="image/png",
                        ),
                    },
                    format="multipart",
                )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            {
                "data": getattr(response, "data", response.content),
                "content_type": response.wsgi_request.META.get("CONTENT_TYPE"),
                "host": response.wsgi_request.META.get("HTTP_HOST"),
            },
        )
        event = Event.objects.get(pk=response.data["id"])
        self.assertTrue(event.cover_image.name.endswith(".png"))

    def test_cover_upload_respects_studio_storage_limit(self):
        plan = SubscriptionPlan.objects.get(slug="free")
        plan.storage_limit_gb = 0
        plan.save(update_fields=["storage_limit_gb", "updated_at"])
        image_buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="blue").save(image_buffer, format="PNG")
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            self.list_url,
            {
                "studio_id": str(self.studio.pk),
                "title": "Over-quota Cover",
                "cover_image": SimpleUploadedFile(
                    "over-quota.png",
                    image_buffer.getvalue(),
                    content_type="image/png",
                ),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Event.objects.filter(title="Over-quota Cover").exists())

    def test_editors_can_view_and_edit_details_but_not_publish_or_change_settings(self):
        self.client.force_authenticate(self.editor)
        detail = self.client.get(self.detail_url)
        edit = self.client.patch(
            self.detail_url,
            {"title": "Edited by editor"},
            format="json",
        )
        publish = self.client.post(
            reverse("events:event-publish", args=[self.event.pk])
        )
        settings = self.client.patch(
            self.settings_url,
            {"allow_download": False},
            format="json",
        )

        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(edit.status_code, status.HTTP_200_OK)
        self.assertEqual(publish.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(settings.status_code, status.HTTP_403_FORBIDDEN)

    def test_password_is_hashed_never_returned_and_required_for_guest_access(self):
        self.client.force_authenticate(self.owner)
        update = self.client.patch(
            self.settings_url,
            {
                "access_type": EventAccessType.PASSWORD_PROTECTED,
                "password": "GallerySecret!42",
            },
            format="json",
        )
        settings = EventSettings.objects.get(event=self.event)
        self.assertEqual(update.status_code, status.HTTP_200_OK)
        self.assertNotIn("password", update.data)
        self.assertNotIn("password_hash", update.data)
        self.assertNotEqual(settings.password_hash, "GallerySecret!42")
        self.assertTrue(settings.check_password("GallerySecret!42"))

        self.publish_event()
        no_password = self.client.get(self.public_url)
        wrong_password = self.client.post(
            self.public_url,
            {"password": "WrongPassword!42"},
            format="json",
        )
        good_password = self.client.post(
            self.public_url,
            {"password": "GallerySecret!42"},
            format="json",
        )

        self.assertEqual(no_password.status_code, status.HTTP_200_OK)
        self.assertTrue(no_password.data["requires_password"])
        self.assertNotIn("title", no_password.data)
        self.assertEqual(wrong_password.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(good_password.status_code, status.HTTP_200_OK)
        self.assertNotIn("public_token", good_password.data)
        self.assertTrue(good_password.data["guest_access_token"])
        self.assertFalse(good_password.data["requires_password"])

        authorized_get = self.client.get(
            self.public_url,
            HTTP_X_GALLERY_ACCESS=good_password.data["guest_access_token"],
        )
        self.assertEqual(authorized_get.status_code, status.HTTP_200_OK)
        self.assertEqual(authorized_get.data["title"], self.event.title)
        self.assertEqual(
            authorized_get.data["guest_access_token"],
            good_password.data["guest_access_token"],
        )

    def test_public_gallery_uses_guest_grant_without_creating_accounts(self):
        self.publish_event()
        user_count = User.objects.count()

        response = self.client.get(self.public_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["title"], self.event.title)
        self.assertTrue(response.data["guest_access_token"])
        self.assertEqual(User.objects.count(), user_count)
        self.assertFalse(self.event.participants.exists())

    def test_password_grant_is_bound_to_the_event(self):
        settings_obj = self.event.settings
        settings_obj.access_type = EventAccessType.PASSWORD_PROTECTED
        settings_obj.set_password("GallerySecret!42")
        settings_obj.save()
        self.publish_event()
        access = self.client.post(
            self.public_url,
            {"password": "GallerySecret!42"},
            format="json",
        )
        other_event = Event.objects.create(
            studio=self.studio,
            created_by=self.owner,
            title="Another protected event",
            status=EventStatus.PUBLISHED,
        )
        other_settings = other_event.settings
        other_settings.access_type = EventAccessType.PASSWORD_PROTECTED
        other_settings.set_password("OtherSecret!42")
        other_settings.save()

        response = self.client.get(
            reverse("events:event-public-access", args=[other_event.public_token]),
            HTTP_X_GALLERY_ACCESS=access.data["guest_access_token"],
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["requires_password"])
        self.assertNotIn("title", response.data)

    def test_password_verification_is_rate_limited(self):
        cache.clear()
        settings_obj = self.event.settings
        settings_obj.access_type = EventAccessType.PASSWORD_PROTECTED
        settings_obj.set_password("GallerySecret!42")
        settings_obj.save()
        self.publish_event()

        responses = [
            self.client.post(
                self.public_url,
                {"password": "WrongPassword!42"},
                format="json",
            )
            for _ in range(6)
        ]

        self.assertEqual(responses[-1].status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_expired_or_disabled_gallery_is_not_publicly_accessible(self):
        self.publish_event()
        settings = self.event.settings
        settings.expiry_date = timezone_now_minus_one_day()
        settings.save(update_fields=["expiry_date"])
        expired = self.client.get(self.public_url)
        settings.expiry_date = None
        settings.allow_gallery_view = False
        settings.save(update_fields=["expiry_date", "allow_gallery_view"])
        disabled = self.client.get(self.public_url)

        self.assertEqual(expired.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(disabled.status_code, status.HTTP_404_NOT_FOUND)

    def test_expiry_date_in_the_past_is_rejected_by_settings_api(self):
        self.client.force_authenticate(self.owner)
        response = self.client.patch(
            self.settings_url,
            {"expiry_date": timezone_now_minus_one_day().isoformat()},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expiry_date", response.data)

    def test_archived_event_must_be_restored_before_publishing_and_is_not_deleted(self):
        self.client.force_authenticate(self.owner)
        archive = self.client.post(
            reverse("events:event-archive", args=[self.event.pk])
        )
        publish = self.client.post(
            reverse("events:event-publish", args=[self.event.pk])
        )
        restore = self.client.post(
            reverse("events:event-restore", args=[self.event.pk])
        )
        publish_restored = self.client.post(
            reverse("events:event-publish", args=[self.event.pk])
        )

        self.assertEqual(archive.status_code, status.HTTP_200_OK)
        self.assertEqual(archive.data["status"], EventStatus.ARCHIVED)
        self.assertEqual(publish.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(restore.data["status"], EventStatus.DRAFT)
        self.assertEqual(publish_restored.data["status"], EventStatus.PUBLISHED)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.assertTrue(Event.objects.filter(pk=self.event.pk).first().settings)

    def test_direct_model_save_cannot_publish_archived_event(self):
        self.event.status = EventStatus.ARCHIVED
        self.event.save(update_fields=["status"])
        self.event.status = EventStatus.PUBLISHED

        with self.assertRaises(DjangoValidationError):
            self.event.save(update_fields=["status"])

    def test_super_admin_can_access_events_across_studios(self):
        User.objects.create_superuser(
            email="events-admin@example.com",
            password="AdminPassword!234",
            first_name="Platform",
        )
        admin = User.objects.get(email="events-admin@example.com")
        other_event = Event.objects.create(
            studio=self.other_studio,
            title="Other Studio Wedding",
        )
        self.client.force_authenticate(admin)

        listing = self.client.get(self.list_url)
        detail = self.client.get(reverse("events:event-detail", args=[other_event.pk]))

        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listing.data), 2)
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

    def test_guest_without_published_event_cannot_access_gallery(self):
        response = self.client.get(self.public_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_guest_cannot_access_gallery_when_public_flag_is_off(self):
        self.publish_event()
        self.event.refresh_from_db()
        self.event.is_public_gallery = False
        self.event.save(update_fields=["is_public_gallery", "updated_at"])

        response = self.client.get(self.public_url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


def timezone_now_minus_one_day():
    from datetime import timedelta

    from django.utils import timezone

    return timezone.now() - timedelta(days=1)
