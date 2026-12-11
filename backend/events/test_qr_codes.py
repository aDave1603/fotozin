import io
import tempfile

import cv2
import numpy
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import (
    PhotographerStudio,
    StudioMemberRole,
    StudioMembership,
    UserRole,
)
from events.models import Event, EventAccessType, EventQRCode, EventStatus
from galleries.storage import private_media_storage


User = get_user_model()


class EventQRCodeAPITests(TestCase):
    def setUp(self):
        self.media_root = tempfile.TemporaryDirectory()
        self.original_location = private_media_storage._location
        private_media_storage._location = self.media_root.name
        private_media_storage.__dict__.pop("location", None)
        private_media_storage.__dict__.pop("base_url", None)

        self.client = APIClient()
        self.owner = self.create_user("qr-owner@example.com")
        self.other_owner = self.create_user("qr-other@example.com")
        self.editor = self.create_user("qr-editor@example.com")
        self.studio = PhotographerStudio.objects.create(
            owner=self.owner,
            name="QR Test Studio",
        )
        self.other_studio = PhotographerStudio.objects.create(
            owner=self.other_owner,
            name="Other QR Studio",
        )
        StudioMembership.objects.create(
            studio=self.studio,
            user=self.editor,
            member_role=StudioMemberRole.EDITOR,
        )
        self.event = Event.objects.create(
            studio=self.studio,
            created_by=self.owner,
            title="QR Test Wedding",
            event_type="wedding",
        )
        self.event.status = EventStatus.PUBLISHED
        self.event.is_public_gallery = True
        self.event.save(update_fields=["status", "is_public_gallery", "updated_at"])
        self.list_url = reverse(
            "events:event-qr-code-list",
            args=[self.event.pk],
        )
        self.client.force_authenticate(self.owner)

    def tearDown(self):
        private_media_storage._location = self.original_location
        private_media_storage.__dict__.pop("location", None)
        private_media_storage.__dict__.pop("base_url", None)
        self.media_root.cleanup()

    def create_user(self, email):
        return User.objects.create_user(
            email=email,
            password="SecurePass!234",
            first_name=email.split("@")[0],
            role=UserRole.PHOTOGRAPHER,
        )

    def create_qr(self, payload=None):
        return self.client.post(
            self.list_url,
            payload or {},
            format="json",
        )

    def resolve(self, qr_code):
        return self.client.get(
            reverse(
                "events:public-qr-resolve",
                args=[qr_code.qr_token],
            )
        )

    def test_generate_stores_private_png_and_resolves_to_existing_public_gallery(self):
        generated = self.create_qr()

        self.assertEqual(generated.status_code, status.HTTP_201_CREATED, generated.data)
        qr_code = EventQRCode.objects.get(pk=generated.data["id"])
        self.assertTrue(qr_code.qr_image.storage.exists(qr_code.qr_image.name))
        self.assertTrue(qr_code.target_url.endswith(f"/qr/{qr_code.qr_token}/"))
        self.assertNotIn(qr_code.qr_image.name, str(generated.data))
        with qr_code.qr_image.open("rb") as source:
            image_bytes = source.read()
        image = cv2.imdecode(
            numpy.frombuffer(image_bytes, dtype=numpy.uint8),
            cv2.IMREAD_COLOR,
        )
        decoded_url, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
        self.assertEqual(decoded_url, qr_code.target_url)
        self.assertEqual(
            generated.data["gallery_url"],
            f"http://localhost:5173/gallery/{self.event.public_token}/",
        )

        public_resolve = self.resolve(qr_code)
        self.client.force_authenticate(user=None)
        gallery_access = self.client.get(
            reverse("events:event-public-access", args=[self.event.public_token])
        )

        self.assertEqual(public_resolve.status_code, status.HTTP_200_OK)
        self.assertEqual(
            public_resolve.data["gallery_url"],
            generated.data["gallery_url"],
        )
        self.assertEqual(gallery_access.status_code, status.HTTP_200_OK)
        self.assertEqual(gallery_access.data["title"], self.event.title)

    def test_identical_generation_is_idempotent_and_additional_qrs_are_independent(self):
        first = self.create_qr()
        duplicate = self.create_qr()
        second = self.create_qr({"create_another": True})

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(duplicate.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["id"], duplicate.data["id"])
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(first.data["id"], second.data["id"])
        self.assertEqual(EventQRCode.objects.filter(event=self.event).count(), 2)

    def test_regeneration_and_deletion_only_affect_the_selected_code(self):
        first = self.create_qr()
        second = self.create_qr({"create_another": True})
        first_code = EventQRCode.objects.get(pk=first.data["id"])
        second_code = EventQRCode.objects.get(pk=second.data["id"])
        old_token = first_code.qr_token
        image_storage = first_code.qr_image.storage

        regenerated = self.client.post(
            reverse(
                "events:event-qr-code-regenerate",
                args=[self.event.pk, first_code.pk],
            )
        )
        first_code.refresh_from_db()
        image_name = first_code.qr_image.name
        old_resolution = self.client.get(
            reverse("events:public-qr-resolve", args=[old_token])
        )
        other_resolution = self.resolve(second_code)
        with self.captureOnCommitCallbacks(execute=True):
            delete = self.client.delete(
                reverse(
                    "events:event-qr-code-detail",
                    args=[self.event.pk, first_code.pk],
                )
            )
        listing = self.client.get(self.list_url)
        first_resolution = self.resolve(first_code)
        direct_gallery = self.client.get(
            reverse("events:event-public-access", args=[self.event.public_token])
        )

        self.assertEqual(regenerated.status_code, status.HTTP_200_OK)
        self.assertNotEqual(first_code.qr_token, old_token)
        self.assertEqual(old_resolution.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(other_resolution.status_code, status.HTTP_200_OK)
        self.assertEqual(delete.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(EventQRCode.objects.filter(pk=first.data["id"]).exists())
        self.assertFalse(image_storage.exists(image_name))
        self.assertTrue(EventQRCode.objects.filter(pk=second.data["id"]).exists())
        self.assertEqual([item["id"] for item in listing.data], [second.data["id"]])
        self.assertEqual(first_resolution.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(direct_gallery.status_code, status.HTTP_200_OK)

    def test_download_is_authenticated_and_custom_colors_must_remain_scannable(self):
        generated = self.create_qr()
        qr_code = EventQRCode.objects.get(pk=generated.data["id"])
        image_response = self.client.get(
            reverse(
                "events:event-qr-code-image",
                args=[self.event.pk, qr_code.pk],
            )
        )
        image_bytes = b"".join(image_response.streaming_content)
        image_response.close()
        image = Image.open(io.BytesIO(image_bytes))

        self.assertEqual(image_response.status_code, status.HTTP_200_OK)
        self.assertEqual(image.format, "PNG")

        low_contrast = self.client.post(
            self.list_url,
            {
                "foreground_color": "#EEEEEE",
                "background_color": "#FFFFFF",
            },
            format="json",
        )
        self.assertEqual(low_contrast.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.force_authenticate(user=None)
        unauthenticated_image = self.client.get(
            reverse(
                "events:event-qr-code-image",
                args=[self.event.pk, qr_code.pk],
            )
        )
        self.assertEqual(unauthenticated_image.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_event_and_membership_isolation_is_enforced(self):
        qr_response = self.create_qr()
        qr_code = EventQRCode.objects.get(pk=qr_response.data["id"])
        self.client.force_authenticate(self.editor)
        editor_response = self.client.get(self.list_url)
        self.client.force_authenticate(self.other_owner)
        foreign_event_response = self.client.get(self.list_url)
        foreign_qr_response = self.client.get(
            reverse(
                "events:event-qr-code-detail",
                args=[self.event.pk, qr_code.pk],
            )
        )

        self.assertEqual(editor_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(foreign_event_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(foreign_qr_response.status_code, status.HTTP_404_NOT_FOUND)

    def test_password_protected_expired_and_disabled_gallery_behavior_is_reused(self):
        generated = self.create_qr()
        qr_code = EventQRCode.objects.get(pk=generated.data["id"])
        settings_obj = self.event.settings
        settings_obj.access_type = EventAccessType.PASSWORD_PROTECTED
        settings_obj.set_password("GallerySecret!42")
        settings_obj.save()
        self.client.force_authenticate(user=None)

        resolved = self.resolve(qr_code)
        password_gate = self.client.get(
            reverse("events:event-public-access", args=[self.event.public_token])
        )
        self.assertEqual(resolved.status_code, status.HTTP_200_OK)
        self.assertTrue(password_gate.data["requires_password"])

        settings_obj.expiry_date = timezone.now() - timezone.timedelta(minutes=1)
        settings_obj.save()
        expired = self.resolve(qr_code)
        self.assertEqual(expired.status_code, status.HTTP_404_NOT_FOUND)

        settings_obj.expiry_date = None
        settings_obj.is_active = False
        settings_obj.save()
        disabled = self.resolve(qr_code)
        self.assertEqual(disabled.status_code, status.HTTP_404_NOT_FOUND)
