import io
import tempfile
import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import TestCase, override_settings
from django.utils import timezone
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import (
    PhotographerStudio,
    StudioMemberRole,
    StudioMembership,
    UserRole,
)
from events.models import Event, EventAccessType, EventQRCode, EventSettings, EventStatus
from events.public_access import validate_gallery_access
from galleries.models import (
    CustomerSelfieSearch,
    DownloadLog,
    MediaType,
    Photo,
    UploadBatch,
    UploadBatchStatus,
)
from galleries.storage import private_media_storage
from subscriptions.models import SubscriptionPlan
from subscriptions.usage import usage_snapshot
from ai_processing.models import (
    DetectedFace,
    EventFaceConsent,
    PersonGroup,
    PersonGroupFace,
)


User = get_user_model()


class EventMediaAPITests(TestCase):
    def setUp(self):
        self.media_root = tempfile.TemporaryDirectory()
        self.original_location = private_media_storage._location
        private_media_storage._location = self.media_root.name
        private_media_storage.__dict__.pop("location", None)
        private_media_storage.__dict__.pop("base_url", None)

        self.client = APIClient()
        self.owner = self.create_user("media-owner@example.com")
        self.other_owner = self.create_user("media-other@example.com")
        self.editor = self.create_user("media-editor@example.com")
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
        self.event = Event.objects.create(
            studio=self.studio,
            title="Wedding",
            event_type="wedding",
        )
        self.media_url = reverse(
            "galleries:event-media-list",
            args=[self.event.pk],
        )

    def tearDown(self):
        private_media_storage._location = self.original_location
        private_media_storage.__dict__.pop("location", None)
        private_media_storage.__dict__.pop("base_url", None)
        self.media_root.cleanup()

    def create_user(self, email, role=UserRole.PHOTOGRAPHER):
        return User.objects.create_user(
            email=email,
            password="SecurePass!234",
            first_name=email.split("@")[0],
            role=role,
        )

    def image_upload(self, name="wedding.jpg"):
        output = io.BytesIO()
        Image.new("RGB", (32, 24), color="purple").save(output, format="JPEG")
        return SimpleUploadedFile(name, output.getvalue(), content_type="image/jpeg")

    def authenticate(self, user=None):
        self.client.force_authenticate(user or self.owner)

    def publish_event(self):
        self.authenticate()
        return self.client.post(
            reverse("events:event-publish", args=[self.event.pk])
        )

    def test_single_upload_stores_private_file_and_returns_metadata_and_thumbnail(self):
        self.authenticate()
        response = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            getattr(response, "data", response.content),
        )
        asset = Photo.objects.get()
        self.assertEqual(asset.media_type, "image")
        self.assertEqual((asset.width, asset.height), (32, 24))
        self.assertGreater(asset.file_size, 0)
        self.assertTrue(asset.thumbnail_file)
        self.assertNotIn("private_media", response.data["media"]["file_url"])
        self.assertTrue(asset.image_file.storage.exists(asset.image_file.name))
        self.assertEqual(UploadBatch.objects.get().status, UploadBatchStatus.COMPLETED)
        file_response = self.client.get(
            reverse(
                "galleries:event-media-file",
                args=[self.event.pk, asset.pk, "file"],
            )
        )
        thumbnail_response = self.client.get(
            reverse(
                "galleries:event-media-file",
                args=[self.event.pk, asset.pk, "thumbnail"],
            )
        )
        self.assertEqual(file_response.status_code, status.HTTP_200_OK)
        self.assertEqual(thumbnail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(file_response["X-Content-Type-Options"], "nosniff")
        self.assertTrue(b"".join(file_response.streaming_content))
        usage = usage_snapshot(self.studio)
        expected_bytes = asset.image_file.size + asset.thumbnail_file.size
        self.assertEqual(usage["storage_used_bytes"], expected_bytes)

    def test_upload_rejects_files_that_exceed_storage_or_photo_limits(self):
        plan = SubscriptionPlan.objects.get(slug="free")
        plan.storage_limit_gb = 0
        plan.max_photos = 100
        plan.save(update_fields=["storage_limit_gb", "max_photos", "updated_at"])
        self.authenticate()

        over_storage = self.client.post(
            self.media_url,
            {"file": self.image_upload("storage-limit.jpg")},
            format="multipart",
        )
        self.assertEqual(over_storage.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Photo.objects.filter(event=self.event).exists())

        plan.storage_limit_gb = 1
        plan.max_photos = 0
        plan.save(update_fields=["storage_limit_gb", "max_photos", "updated_at"])
        over_photo_limit = self.client.post(
            self.media_url,
            {"file": self.image_upload("photo-limit.jpg")},
            format="multipart",
        )
        self.assertEqual(over_photo_limit.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Photo.objects.filter(event=self.event).exists())

    def test_archived_media_is_excluded_from_storage_usage(self):
        self.authenticate()
        response = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        asset = Photo.objects.get(pk=response.data["media"]["id"])
        asset.is_deleted = True
        asset.save(update_fields=["is_deleted", "updated_at"])

        self.assertEqual(usage_snapshot(self.studio)["storage_used_bytes"], 0)

    def test_image_content_is_validated_and_unsupported_files_are_reported(self):
        self.authenticate()
        bad_image = SimpleUploadedFile(
            "bad.jpg",
            b"not an image",
            content_type="image/jpeg",
        )
        response = self.client.post(
            self.media_url,
            {"file": bad_image},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("corrupted or unsupported", response.data["detail"])
        self.assertFalse(Photo.objects.exists())
        self.assertEqual(UploadBatch.objects.get().failed_files, 1)

    def test_unrelated_photographer_cannot_list_or_stream_event_media(self):
        self.authenticate()
        upload = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        asset_id = upload.data["media"]["id"]
        self.authenticate(self.other_owner)
        listing = self.client.get(self.media_url)
        file_response = self.client.get(
            reverse(
                "galleries:event-media-file",
                args=[self.event.pk, asset_id, "file"],
            )
        )

        self.assertEqual(listing.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(file_response.status_code, status.HTTP_404_NOT_FOUND)

    def test_inactive_member_cannot_access_media_and_editor_cannot_manage_publication(self):
        self.authenticate()
        upload = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        asset_id = upload.data["media"]["id"]
        StudioMembership.objects.filter(
            studio=self.studio,
            user=self.editor,
        ).update(is_active=False)
        self.authenticate(self.editor)
        listing = self.client.get(self.media_url)
        self.assertEqual(listing.status_code, status.HTTP_404_NOT_FOUND)

        StudioMembership.objects.filter(
            studio=self.studio,
            user=self.editor,
        ).update(is_active=True)
        publish = self.client.patch(
            reverse(
                "galleries:event-media-detail",
                args=[self.event.pk, asset_id],
            ),
            {"is_published": True},
            format="json",
        )
        self.assertEqual(publish.status_code, status.HTTP_403_FORBIDDEN)

    def test_editors_can_upload_but_cannot_bulk_archive_through_direct_api(self):
        self.authenticate(self.editor)
        upload = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        asset_id = upload.data["media"]["id"]
        response = self.client.post(
            reverse("galleries:event-media-bulk-action", args=[self.event.pk]),
            {"action": "archive", "media_ids": [asset_id]},
            format="json",
        )

        self.assertEqual(upload.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Photo.objects.get(pk=asset_id).is_deleted)

    def test_batch_tracks_individual_failures_and_supports_retry(self):
        self.authenticate()
        good_id = uuid.uuid4()
        retry_id = uuid.uuid4()
        response = self.client.post(
            reverse("galleries:event-media-batch-create", args=[self.event.pk]),
            {
                "files": [
                    {"client_file_id": str(good_id), "original_filename": "good.jpg"},
                    {"client_file_id": str(retry_id), "original_filename": "retry.jpg"},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        batch_id = response.data["id"]
        file_url = reverse(
            "galleries:media-batch-file-upload",
            args=[batch_id, good_id],
        )
        uploaded = self.client.post(
            file_url,
            {"file": self.image_upload("good.jpg")},
            format="multipart",
        )
        failed = self.client.post(
            reverse(
                "galleries:media-batch-file-upload",
                args=[batch_id, retry_id],
            ),
            {
                "file": SimpleUploadedFile(
                    "not-image.exe",
                    b"MZ invalid payload",
                    content_type="application/octet-stream",
                )
            },
            format="multipart",
        )
        completed = self.client.post(
            reverse("galleries:media-batch-complete", args=[batch_id])
        )

        self.assertEqual(uploaded.status_code, status.HTTP_201_CREATED)
        self.assertEqual(failed.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(completed.data["status"], UploadBatchStatus.PARTIALLY_FAILED)
        self.assertEqual(completed.data["successful_files"], 1)
        self.assertEqual(completed.data["failed_files"], 1)
        failed_media = self.client.get(self.media_url, {"filter": "failed"})
        self.assertEqual(failed_media.status_code, status.HTTP_200_OK)
        self.assertEqual(
            len(failed_media.data["upload_failures"]),
            1,
        )
        self.assertEqual(
            failed_media.data["upload_failures"][0]["original_filename"],
            "retry.jpg",
        )
        self.assertTrue(failed_media.data["upload_failures"][0]["error_message"])
        self.assertEqual(failed_media.data["overview"]["upload_failed"], 1)

        retried = self.client.post(
            reverse(
                "galleries:media-batch-file-upload",
                args=[batch_id, retry_id],
            ),
            {"file": self.image_upload("retry.jpg")},
            format="multipart",
        )
        completed = self.client.post(
            reverse("galleries:media-batch-complete", args=[batch_id])
        )
        self.assertEqual(retried.status_code, status.HTTP_201_CREATED)
        self.assertEqual(completed.data["status"], UploadBatchStatus.COMPLETED)
        self.assertEqual(completed.data["successful_files"], 2)
        self.assertEqual(completed.data["failed_files"], 0)

    def test_media_archive_blocks_file_access_and_can_be_restored(self):
        self.authenticate()
        upload = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        asset_id = upload.data["media"]["id"]
        detail_url = reverse(
            "galleries:event-media-detail",
            args=[self.event.pk, asset_id],
        )
        archive = self.client.delete(detail_url)
        listing = self.client.get(self.media_url)
        blocked_file = self.client.get(
            reverse(
                "galleries:event-media-file",
                args=[self.event.pk, asset_id, "file"],
            )
        )
        restore = self.client.post(
            reverse(
                "galleries:event-media-restore",
                args=[self.event.pk, asset_id],
            )
        )
        self.assertEqual(archive.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(listing.data["overview"]["total"], 0)
        self.assertEqual(blocked_file.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(restore.status_code, status.HTTP_200_OK)
        self.assertFalse(Photo.objects.get(pk=asset_id).is_deleted)

    def test_deleting_event_removes_all_event_files_and_frees_storage(self):
        self.authenticate()
        uploaded = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        self.assertEqual(uploaded.status_code, status.HTTP_201_CREATED)
        photo = Photo.objects.get(pk=uploaded.data["media"]["id"])

        qr_response = self.client.post(
            reverse("events:event-qr-code-list", args=[self.event.pk]),
            {"create_another": True},
            format="json",
        )
        self.assertEqual(qr_response.status_code, status.HTTP_201_CREATED)
        qr_code = EventQRCode.objects.get(pk=qr_response.data["id"])

        with override_settings(MEDIA_ROOT=self.media_root.name):
            self.event.refresh_from_db()
            self.event.cover_image.save(
                "cover.jpg",
                self.image_upload("cover.jpg"),
                save=True,
            )
            self.event.qr_code_file.save(
                "legacy-qr.png",
                SimpleUploadedFile("legacy-qr.png", b"legacy qr"),
                save=True,
            )
            selfie_search = CustomerSelfieSearch(
                studio=self.studio,
                event=self.event,
                selfie_file=SimpleUploadedFile("selfie.jpg", b"selfie"),
            )
            selfie_search.save()

            stored_files = [
                (photo.image_file.storage, photo.image_file.name),
                (photo.thumbnail_file.storage, photo.thumbnail_file.name),
                (qr_code.qr_image.storage, qr_code.qr_image.name),
                (self.event.cover_image.storage, self.event.cover_image.name),
                (self.event.qr_code_file.storage, self.event.qr_code_file.name),
                (selfie_search.selfie_file.storage, selfie_search.selfie_file.name),
            ]
            self.assertGreater(usage_snapshot(self.studio)["storage_used_bytes"], 0)

            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.delete(
                    reverse("events:event-detail", args=[self.event.pk])
                )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())
        self.assertFalse(Photo.objects.filter(event_id=self.event.pk).exists())
        self.assertFalse(EventQRCode.objects.filter(event_id=self.event.pk).exists())
        self.assertFalse(
            CustomerSelfieSearch.objects.filter(event_id=self.event.pk).exists()
        )
        for storage, name in stored_files:
            self.assertFalse(storage.exists(name))
        self.assertEqual(usage_snapshot(self.studio)["storage_used_bytes"], 0)

    def test_super_admin_can_access_tenant_media(self):
        self.authenticate()
        self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        admin = self.create_user("media-admin@example.com", UserRole.SUPER_ADMIN)
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        self.authenticate(admin)
        response = self.client.get(self.media_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["overview"]["total"], 1)

    def test_unauthenticated_user_and_archived_event_cannot_upload(self):
        unauthenticated = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        self.assertEqual(unauthenticated.status_code, status.HTTP_401_UNAUTHORIZED)

        self.authenticate()
        self.event.status = EventStatus.ARCHIVED
        self.event.save(update_fields=["status", "updated_at"])
        archived_upload = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        self.assertEqual(archived_upload.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Photo.objects.exists())

    def test_media_asset_rejects_mismatched_event_and_studio(self):
        other_event = Event.objects.create(
            studio=self.other_studio,
            title="Another studio event",
        )
        with self.assertRaises(DjangoValidationError):
            Photo.objects.create(
                studio=self.studio,
                event=other_event,
                original_filename="invalid.jpg",
            )

    def test_public_gallery_media_obeys_publication_password_expiry_and_download_settings(self):
        self.authenticate()
        upload = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        asset_id = upload.data["media"]["id"]
        self.client.patch(
            reverse(
                "galleries:event-media-detail",
                args=[self.event.pk, asset_id],
            ),
            {"is_published": True},
            format="json",
        )
        public_url = reverse(
            "galleries:public-gallery-media-list",
            args=[self.event.public_token],
        )
        public_file_url = reverse(
            "galleries:public-gallery-media-file",
            args=[self.event.public_token, asset_id, "file"],
        )
        settings_obj = EventSettings.objects.get(event=self.event)
        settings_obj.access_type = EventAccessType.PASSWORD_PROTECTED
        settings_obj.set_password("GallerySecret!42")
        settings_obj.allow_download = False
        settings_obj.save()
        self.publish_event()

        self.client.force_authenticate(user=None)
        unauthorized = self.client.get(public_url)
        password_access = self.client.post(
            reverse("events:event-public-access", args=[self.event.public_token]),
            {"password": "GallerySecret!42"},
            format="json",
        )
        access_token = password_access.data["guest_access_token"]
        gallery_headers = {"HTTP_X_GALLERY_ACCESS": access_token}
        media_response = self.client.get(public_url, **gallery_headers)
        download = self.client.get(
            f"{public_file_url}?download=true",
            **gallery_headers,
        )

        self.assertEqual(unauthorized.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(password_access.status_code, status.HTTP_200_OK)
        self.assertEqual(media_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(media_response.data["results"]), 1)
        self.assertNotIn("id", media_response.data["results"][0])
        self.assertFalse(media_response.data["allow_download"])
        self.assertEqual(download.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(DownloadLog.objects.exists())

        settings_obj.allow_download = True
        settings_obj.save()
        allowed_download = self.client.get(
            f"{public_file_url}?download=true",
            **gallery_headers,
        )
        self.assertEqual(allowed_download.status_code, status.HTTP_200_OK)
        log = DownloadLog.objects.get(photo_id=asset_id)
        grant = validate_gallery_access(self.event, access_token)
        self.assertEqual(log.guest_session_token, grant["session_id"])
        allowed_download.close()

        settings_obj.expiry_date = timezone.now() - timezone.timedelta(minutes=1)
        settings_obj.save()
        expired = self.client.get(
            public_url,
            **gallery_headers,
        )
        self.assertEqual(expired.status_code, status.HTTP_404_NOT_FOUND)

    def test_public_gallery_separates_media_types_and_supports_video_ranges(self):
        self.authenticate()
        image_response = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        image_id = image_response.data["media"]["id"]
        self.client.patch(
            reverse("galleries:event-media-detail", args=[self.event.pk, image_id]),
            {"is_published": True},
            format="json",
        )
        video = Photo.objects.create(
            studio=self.studio,
            event=self.event,
            image_file=SimpleUploadedFile(
                "clip.mp4",
                b"0123456789",
                content_type="video/mp4",
            ),
            original_filename="clip.mp4",
            file_size_bytes=10,
            mime_type="video/mp4",
            media_type=MediaType.VIDEO,
            is_published=True,
        )
        self.publish_event()
        public_url = reverse(
            "galleries:public-gallery-media-list",
            args=[self.event.public_token],
        )
        access = self.client.get(
            reverse("events:event-public-access", args=[self.event.public_token])
        )
        headers = {"HTTP_X_GALLERY_ACCESS": access.data["guest_access_token"]}
        images = self.client.get(public_url, {"type": "image"}, **headers)
        disabled_videos = self.client.get(public_url, {"type": "video"}, **headers)

        self.assertEqual(images.status_code, status.HTTP_200_OK)
        self.assertEqual(images.data["count"], 1)
        self.assertEqual(disabled_videos.status_code, status.HTTP_404_NOT_FOUND)

        settings_obj = self.event.settings
        settings_obj.allow_video_view = True
        settings_obj.save()
        videos = self.client.get(public_url, {"type": "video"}, **headers)
        video_file_url = reverse(
            "galleries:public-gallery-media-file",
            args=[self.event.public_token, video.pk, "file"],
        )
        ranged_video = self.client.get(
            video_file_url,
            HTTP_RANGE="bytes=2-5",
            **headers,
        )

        self.assertEqual(videos.status_code, status.HTTP_200_OK)
        self.assertEqual(videos.data["count"], 1)
        self.assertEqual(ranged_video.status_code, status.HTTP_206_PARTIAL_CONTENT)
        self.assertEqual(ranged_video["Content-Range"], "bytes 2-5/10")

    def test_public_people_only_returns_confirmed_visible_groups_and_event_photos(self):
        self.authenticate()
        upload = self.client.post(
            self.media_url,
            {"file": self.image_upload()},
            format="multipart",
        )
        photo_id = upload.data["media"]["id"]
        self.client.patch(
            reverse("galleries:event-media-detail", args=[self.event.pk, photo_id]),
            {"is_published": True},
            format="json",
        )
        second_upload = self.client.post(
            self.media_url,
            {"file": self.image_upload("wedding-2.jpg")},
            format="multipart",
        )
        second_photo_id = second_upload.data["media"]["id"]
        self.client.patch(
            reverse(
                "galleries:event-media-detail",
                args=[self.event.pk, second_photo_id],
            ),
            {"is_published": True},
            format="json",
        )
        self.publish_event()
        settings_obj = self.event.settings
        settings_obj.face_processing_enabled = True
        settings_obj.save()
        EventFaceConsent.objects.create(
            event=self.event,
            confirmed_by=self.owner,
            notice_version="test",
        )
        face = DetectedFace.objects.create(
            studio=self.studio,
            event=self.event,
            photo_id=photo_id,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            ordinal=0,
            bbox=[1, 1, 10, 10],
            confidence=0.99,
            encrypted_embedding="must-not-leak",
        )
        second_face = DetectedFace.objects.create(
            studio=self.studio,
            event=self.event,
            photo_id=second_photo_id,
            pipeline_version=face.pipeline_version,
            ordinal=0,
            bbox=[1, 1, 10, 10],
            confidence=0.99,
            encrypted_embedding="second-face-secret",
        )
        hidden_face = DetectedFace.objects.create(
            studio=self.studio,
            event=self.event,
            photo_id=photo_id,
            pipeline_version=face.pipeline_version,
            ordinal=1,
            bbox=[12, 12, 20, 20],
            confidence=0.8,
            encrypted_embedding="hidden-face-secret",
        )
        review_face = DetectedFace.objects.create(
            studio=self.studio,
            event=self.event,
            photo_id=photo_id,
            pipeline_version=face.pipeline_version,
            ordinal=2,
            bbox=[22, 22, 30, 30],
            confidence=0.7,
            encrypted_embedding="review-face-secret",
        )
        visible_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            display_name="A confirmed guest",
            pipeline_version=face.pipeline_version,
            is_confirmed=True,
            cover_face=face,
        )
        duplicate_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            display_name="Duplicate face group",
            pipeline_version=face.pipeline_version,
            is_confirmed=True,
            cover_face=second_face,
        )
        hidden_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            display_name="Hidden guest",
            pipeline_version=face.pipeline_version,
            is_confirmed=True,
            is_hidden=True,
        )
        review_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            display_name="Needs review",
            pipeline_version=face.pipeline_version,
        )
        for group, assigned_face in (
            (visible_group, face),
            (hidden_group, hidden_face),
            (review_group, review_face),
        ):
            PersonGroupFace.objects.create(
                studio=self.studio,
                event=self.event,
                group=group,
                face=assigned_face,
            )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=duplicate_group,
            face=second_face,
        )
        different_face = DetectedFace.objects.create(
            studio=self.studio,
            event=self.event,
            photo_id=second_photo_id,
            pipeline_version=face.pipeline_version,
            ordinal=1,
            bbox=[12, 12, 20, 20],
            confidence=0.85,
            encrypted_embedding="different-face",
        )
        different_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            display_name="Different guest",
            pipeline_version=face.pipeline_version,
            is_confirmed=True,
            cover_face=different_face,
        )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=different_group,
            face=different_face,
        )
        access = self.client.get(
            reverse("events:event-public-access", args=[self.event.public_token])
        )
        headers = {"HTTP_X_GALLERY_ACCESS": access.data["guest_access_token"]}
        people_url = reverse(
            "galleries:public-gallery-people-list",
            args=[self.event.public_token],
        )

        self.client.force_authenticate(user=None)
        embeddings = {
            "must-not-leak": [1.0, 0.0],
            "second-face-secret": [0.99, 0.1],
            "different-face": [0.0, 1.0],
        }
        with patch(
            "galleries.views.decrypt_embedding",
            side_effect=embeddings.__getitem__,
        ):
            groups = self.client.get(people_url, **headers)
            self.assertEqual(groups.status_code, status.HTTP_200_OK, groups.data)
            self.assertEqual(groups.data["count"], 2)
            self.assertEqual(
                groups.data["results"][0]["key"],
                visible_group.public_token,
            )
            self.assertEqual(groups.data["results"][0]["name"], "A confirmed guest")
            self.assertEqual(groups.data["results"][0]["photo_count"], 2)
            self.assertEqual(
                groups.data["results"][1]["name"],
                "Different guest",
            )
            self.assertEqual(groups.data["results"][1]["photo_count"], 1)
            cover_url = reverse(
                "galleries:public-gallery-person-cover",
                args=[self.event.public_token, visible_group.public_token],
            )
            self.assertIn("/cover/", groups.data["results"][0]["cover_url"])
            self.assertEqual(
                self.client.get(cover_url).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            cover = self.client.get(cover_url, **headers)
            self.assertEqual(cover.status_code, status.HTTP_200_OK)
            self.assertEqual(cover["Content-Type"], "image/jpeg")
            self.assertEqual(Image.open(io.BytesIO(cover.content)).size, (14, 14))
            self.assertNotIn("must-not-leak", str(groups.data))
            self.assertNotIn(str(visible_group.pk), str(groups.data))

            photos = self.client.get(
                reverse(
                    "galleries:public-gallery-person-photos",
                    args=[self.event.public_token, visible_group.public_token],
                ),
                **headers,
            )
        self.assertEqual(photos.status_code, status.HTTP_200_OK)
        self.assertEqual(photos.data["count"], 2)
        self.assertNotIn("encrypted_embedding", str(photos.data))
        self.assertNotIn("id", photos.data["results"][0])

        settings_obj.allow_ai_people = False
        settings_obj.save()
        disabled_people = self.client.get(people_url, **headers)
        self.assertEqual(disabled_people.status_code, status.HTTP_404_NOT_FOUND)
