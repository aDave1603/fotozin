import io
import tempfile
from datetime import date, timedelta
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import (
    PhotographerStudio,
    StudioMemberRole,
    StudioMembership,
    UserRole,
)
from events.models import Event
from galleries.models import AIProcessingStatus, MediaType, Photo
from galleries.storage import private_media_storage

from ai_processing.models import (
    DetectedFace,
    EventFaceConsent,
    FaceJobPhotoStatus,
    FaceJobStatus,
    FaceProcessingJob,
    FaceProcessingJobPhoto,
    PersonGroup,
    PersonGroupFace,
)
from ai_processing.services import (
    FaceProcessingError,
    archive_photo_face_data,
    encrypt_embedding,
    process_face_job,
    purge_expired_face_data,
    queue_event_photos,
)
from subscriptions.models import AIProcessingUsageRecord, SubscriptionPlan


User = get_user_model()


class EventFaceProcessingTests(TestCase):
    def setUp(self):
        SubscriptionPlan.objects.filter(slug="free").update(
            ai_face_processing_limit=10000
        )
        self.media_root = tempfile.TemporaryDirectory()
        self.original_location = private_media_storage._location
        private_media_storage._location = self.media_root.name
        private_media_storage.__dict__.pop("location", None)
        private_media_storage.__dict__.pop("base_url", None)

        self.key = Fernet.generate_key().decode("ascii")
        self.settings_override = override_settings(
            AI_EMBEDDING_ENCRYPTION_KEY=self.key,
        )
        self.settings_override.enable()
        self.client = APIClient()
        self.owner = self.create_user("face-owner@example.com")
        self.other_owner = self.create_user("face-other@example.com")
        self.editor = self.create_user("face-editor@example.com")
        self.studio = PhotographerStudio.objects.create(
            owner=self.owner,
            name="Face Test Studio",
        )
        self.other_studio = PhotographerStudio.objects.create(
            owner=self.other_owner,
            name="Other Face Studio",
        )
        StudioMembership.objects.create(
            studio=self.studio,
            user=self.editor,
            member_role=StudioMemberRole.EDITOR,
        )
        self.event = Event.objects.create(
            studio=self.studio,
            title="Face Test Wedding",
            event_type="wedding",
            event_date=date.today(),
        )
        self.other_event = Event.objects.create(
            studio=self.other_studio,
            title="Private Event",
            event_type="wedding",
        )
        self.endpoint = reverse(
            "ai_processing:event-face-processing",
            args=[self.event.pk],
        )
        self.consent_endpoint = reverse(
            "ai_processing:event-face-consent",
            args=[self.event.pk],
        )

    def tearDown(self):
        self.settings_override.disable()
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

    def image_upload(self, name="face-test.jpg", color="white"):
        output = io.BytesIO()
        Image.new("RGB", (256, 256), color=color).save(output, format="JPEG")
        return SimpleUploadedFile(name, output.getvalue(), content_type="image/jpeg")

    def create_photo(self, event=None, media_type=MediaType.IMAGE, name="photo.jpg"):
        event = event or self.event
        return Photo.objects.create(
            studio=event.studio,
            event=event,
            uploaded_by=self.owner,
            image_file=self.image_upload(name=name),
            original_filename=name,
            file_size_bytes=128,
            mime_type="image/jpeg" if media_type == MediaType.IMAGE else "video/mp4",
            media_type=media_type,
        )

    def enable_consent(self, user=None):
        self.client.force_authenticate(user or self.owner)
        return self.client.post(
            self.consent_endpoint,
            {"acknowledged": True},
            format="json",
        )

    def add_face(self, photo, ordinal=0, embedding=None):
        return DetectedFace.objects.create(
            studio=photo.studio,
            event=photo.event,
            photo=photo,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            ordinal=ordinal,
            bbox=[10, 10, 80, 90],
            confidence=0.98,
            encrypted_embedding=encrypt_embedding(
                embedding or [1.0] + [0.0] * 127
            ),
        )

    def test_processing_requires_event_attestation_and_cannot_be_enabled_by_settings_patch(self):
        photo = self.create_photo()
        job, queued = queue_event_photos(self.event, self.owner)
        self.assertIsNone(job)
        self.assertEqual(queued, 0)

        self.client.force_authenticate(self.owner)
        direct_enable = self.client.patch(
            reverse("events:event-settings", args=[self.event.pk]),
            {"face_processing_enabled": True},
            format="json",
        )
        self.assertEqual(direct_enable.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(self.event.settings.face_processing_enabled)

        no_acknowledgment = self.client.post(
            self.consent_endpoint,
            {"acknowledged": False},
            format="json",
        )
        self.assertEqual(
            no_acknowledgment.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertFalse(EventFaceConsent.objects.filter(event=self.event).exists())
        self.assertEqual(photo.ai_status, AIProcessingStatus.DISABLED)

    def test_consent_reports_where_to_configure_a_missing_encryption_key(self):
        self.client.force_authenticate(self.owner)
        with override_settings(AI_EMBEDDING_ENCRYPTION_KEY=""):
            response = self.client.post(
                self.consent_endpoint,
                {"acknowledged": True},
                format="json",
            )

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
        self.assertIn("backend/.env", response.data["detail"])
        self.assertFalse(EventFaceConsent.objects.filter(event=self.event).exists())

    def test_owner_attestation_queues_images_but_never_videos(self):
        image = self.create_photo(name="wedding.jpg")
        video = self.create_photo(
            media_type=MediaType.VIDEO,
            name="clip.mp4",
        )
        response = self.enable_consent()

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data["face_processing_enabled"])
        self.assertEqual(response.data["queued_photos"], 1)
        job = FaceProcessingJob.objects.get(event=self.event)
        self.assertEqual(job.total_photos, 1)
        self.assertEqual(job.status, FaceJobStatus.QUEUED)
        image.refresh_from_db()
        video.refresh_from_db()
        self.assertEqual(image.ai_status, AIProcessingStatus.PENDING)
        self.assertEqual(video.ai_status, AIProcessingStatus.DISABLED)
        self.assertEqual(job.photo_items.get().photo_id, image.pk)

    def test_subscription_limit_conflict_does_not_save_consent_or_enable_processing(self):
        SubscriptionPlan.objects.filter(slug="free").update(
            ai_face_processing_limit=0
        )
        self.create_photo()

        response = self.enable_consent()

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            response.data["detail"],
            "AI photo-processing limit reached: configured limit 0 photos, "
            "0 used, 0 remaining on the current subscription; 1 requested.",
        )
        self.assertFalse(EventFaceConsent.objects.filter(event=self.event).exists())
        event_settings = self.event.settings
        event_settings.refresh_from_db()
        self.assertFalse(event_settings.face_processing_enabled)
        self.assertFalse(
            AIProcessingUsageRecord.objects.filter(studio=self.studio).exists()
        )

    def test_ai_limit_blocks_new_images_and_retries_do_not_consume_twice(self):
        plan = SubscriptionPlan.objects.get(slug="free")
        plan.ai_face_processing_limit = 1
        plan.save(update_fields=["ai_face_processing_limit", "updated_at"])
        first_photo = self.create_photo(name="first.jpg")
        settings_obj = self.event.settings
        settings_obj.face_processing_enabled = True
        settings_obj.save(update_fields=["face_processing_enabled", "updated_at"])
        EventFaceConsent.objects.create(
            event=self.event,
            confirmed_by=self.owner,
            notice_version="test-v1",
        )

        first_job, queued = queue_event_photos(self.event, self.owner)
        first_item = first_job.photo_items.get(photo=first_photo)
        usage_record_id = first_item.usage_record_id
        first_item.status = FaceJobPhotoStatus.FAILED
        first_item.save(update_fields=["status", "updated_at"])
        retried_job, retried = queue_event_photos(self.event, self.owner)
        second_photo = self.create_photo(name="second.jpg")

        self.assertEqual(queued, 1)
        self.assertEqual(retried, 1)
        self.assertEqual(
            retried_job.photo_items.get(photo=first_photo).usage_record_id,
            usage_record_id,
        )
        self.assertEqual(AIProcessingUsageRecord.objects.count(), 1)
        with self.assertRaises(FaceProcessingError):
            queue_event_photos(self.event, self.owner)
        self.assertFalse(
            FaceProcessingJobPhoto.objects.filter(photo=second_photo).exists()
        )

    def test_media_upload_automatically_enqueues_only_after_consent_is_active(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        response = self.client.post(
            reverse("galleries:event-media-list", args=[self.event.pk]),
            {"file": self.image_upload(name="new-upload.jpg")},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["ai_processing"]["queued_photos"], 1)
        self.assertEqual(FaceProcessingJob.objects.filter(event=self.event).count(), 1)
        photo = Photo.objects.get(event=self.event)
        self.assertEqual(photo.ai_status, AIProcessingStatus.PENDING)

    def test_editor_cannot_confirm_processing_and_other_tenant_gets_not_found(self):
        self.client.force_authenticate(self.editor)
        editor_response = self.client.post(
            self.consent_endpoint,
            {"acknowledged": True},
            format="json",
        )
        self.assertEqual(editor_response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.other_owner)
        other_event_response = self.client.get(self.endpoint)
        self.assertEqual(other_event_response.status_code, status.HTTP_404_NOT_FOUND)

    def test_inactive_member_cannot_read_ai_processing(self):
        membership = StudioMembership.objects.get(
            studio=self.studio,
            user=self.editor,
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        self.client.force_authenticate(self.editor)

        response = self.client.get(self.endpoint)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_super_admin_can_read_any_event_processing_summary(self):
        admin = User.objects.create_user(
            email="face-admin@example.com",
            password="SecurePass!234",
            first_name="Face Admin",
            role=UserRole.SUPER_ADMIN,
        )
        self.client.force_authenticate(admin)

        response = self.client.get(self.endpoint)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_worker_encrypts_embeddings_and_groups_faces_without_serializing_features(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(
            self.enable_consent().status_code,
            status.HTTP_200_OK,
        )
        photos = [
            self.create_photo(name="one.jpg"),
            self.create_photo(name="two.jpg"),
        ]
        job, queued = queue_event_photos(self.event, self.owner)
        self.assertEqual(queued, 2)
        encrypted = encrypt_embedding([1.0] + [0.0] * 127)
        fake_detection = [
            {
                "bbox": [10, 10, 80, 90],
                "confidence": 0.99,
                "encrypted_embedding": encrypted,
            }
        ]
        with patch("ai_processing.services._detect_faces", return_value=fake_detection):
            self.assertTrue(process_face_job(job.pk))

        job.refresh_from_db()
        self.assertEqual(job.status, FaceJobStatus.COMPLETED)
        self.assertEqual(job.completed_photos, 2)
        self.assertEqual(job.detected_faces, 2)
        self.assertEqual(DetectedFace.objects.filter(event=self.event).count(), 2)
        usage_records = AIProcessingUsageRecord.objects.filter(
            studio=self.studio,
        )
        self.assertEqual(usage_records.count(), 2)
        self.assertEqual(
            sorted(usage_records.values_list("faces_processed", flat=True)),
            [1, 1],
        )
        self.assertFalse(usage_records.filter(processed_at__isnull=True).exists())
        group = PersonGroup.objects.get(event=self.event)
        self.assertEqual(group.face_assignments.count(), 2)
        self.assertNotEqual(
            DetectedFace.objects.first().encrypted_embedding,
            "[1.0," + ",".join(["0.0"] * 127) + "]",
        )

        response = self.client.get(self.endpoint)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["groups"]), 1)
        self.assertNotIn("encrypted_embedding", str(response.data))
        self.assertNotIn("[1.0," + ",".join(["0.0"] * 127) + "]", str(response.data))
        self.assertEqual(photos[0].event_id, self.event.pk)

    def test_completed_zero_face_photo_can_be_retried_only_once(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.enable_consent().status_code, status.HTTP_200_OK)
        photo = self.create_photo(name="missed-face.jpg")

        initial_job, queued = queue_event_photos(self.event, self.owner)
        self.assertEqual(queued, 1)
        with patch("ai_processing.services._detect_faces", return_value=[]):
            self.assertTrue(process_face_job(initial_job.pk))
        item = FaceProcessingJobPhoto.objects.get(photo=photo)
        self.assertEqual(item.attempt_count, 1)
        self.assertEqual(item.detected_face_count, 0)

        retry_response = self.client.post(
            self.endpoint,
            {"retry_no_faces": True},
            format="json",
        )
        self.assertEqual(retry_response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(retry_response.data["queued_photos"], 1)
        retry_job_id = retry_response.data["job"]["id"]
        detection = [{
            "bbox": [10, 10, 80, 90],
            "confidence": 0.84,
            "encrypted_embedding": encrypt_embedding([1.0] + [0.0] * 127),
        }]
        with patch(
            "ai_processing.services._detect_faces",
            return_value=detection,
        ):
            self.assertTrue(process_face_job(retry_job_id))

        item.refresh_from_db()
        self.assertEqual(item.attempt_count, 2)
        self.assertEqual(item.detected_face_count, 1)
        self.assertEqual(DetectedFace.objects.filter(photo=photo).count(), 1)
        self.assertEqual(PersonGroup.objects.filter(event=self.event).count(), 1)
        self.assertEqual(
            AIProcessingUsageRecord.objects.filter(studio=self.studio).count(),
            1,
        )

        second_retry_response = self.client.post(
            self.endpoint,
            {"retry_no_faces": True},
            format="json",
        )
        self.assertEqual(second_retry_response.status_code, status.HTTP_200_OK)
        self.assertEqual(second_retry_response.data["queued_photos"], 0)

    def test_face_group_rename_split_merge_and_cross_event_face_move(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        photo_one = self.create_photo(name="one.jpg")
        photo_two = self.create_photo(name="two.jpg")
        other_photo = self.create_photo(event=self.other_event, name="other.jpg")
        face_one = self.add_face(photo_one, ordinal=0)
        face_two = self.add_face(photo_one, ordinal=1)
        other_face = self.add_face(other_photo)
        first_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
        )
        second_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
        )
        for group, face in ((first_group, face_one), (first_group, face_two)):
            PersonGroupFace.objects.create(
                studio=self.studio,
                event=self.event,
                group=group,
                face=face,
            )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=second_group,
            face=self.add_face(photo_two),
        )

        rename = self.client.patch(
            reverse(
                "ai_processing:person-group-detail",
                args=[self.event.pk, first_group.pk],
            ),
            {"display_name": "Family"},
            format="json",
        )
        self.assertEqual(rename.status_code, status.HTTP_200_OK)
        self.assertTrue(PersonGroup.objects.get(pk=first_group.pk).is_confirmed)

        split = self.client.post(
            reverse(
                "ai_processing:person-group-split",
                args=[self.event.pk, first_group.pk],
            ),
            {"detected_face_ids": [str(face_two.pk)], "display_name": "Guest"},
            format="json",
        )
        self.assertEqual(split.status_code, status.HTTP_201_CREATED, split.data)
        split_group_id = split.data["id"]
        self.assertEqual(
            str(PersonGroupFace.objects.get(face=face_two).group_id),
            split_group_id,
        )

        merge = self.client.post(
            reverse(
                "ai_processing:person-group-merge",
                args=[self.event.pk],
            ),
            {
                "target_group_id": str(first_group.pk),
                "source_group_ids": [str(second_group.pk)],
            },
            format="json",
        )
        self.assertEqual(merge.status_code, status.HTTP_200_OK)
        second_group.refresh_from_db()
        self.assertTrue(second_group.is_hidden)
        self.assertIsNone(second_group.cover_face_id)
        self.assertEqual(second_group.face_assignments.count(), 0)

        wrong_event_move = self.client.post(
            reverse(
                "ai_processing:person-group-face",
                args=[self.event.pk, first_group.pk, other_face.pk],
            ),
            {},
            format="json",
        )
        self.assertEqual(wrong_event_move.status_code, status.HTTP_404_NOT_FOUND)

    def test_people_dashboard_lists_details_unassigned_and_bulk_actions(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        photo_one = self.create_photo(name="group-one.jpg")
        photo_two = self.create_photo(name="group-two.jpg")
        no_face_photo = self.create_photo(name="no-face.jpg")
        no_face_job = FaceProcessingJob.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            status=FaceJobStatus.COMPLETED,
            total_photos=1,
            completed_photos=1,
        )
        FaceProcessingJobPhoto.objects.create(
            job=no_face_job,
            photo=no_face_photo,
            pipeline_version=no_face_job.pipeline_version,
            status=FaceJobPhotoStatus.COMPLETED,
            detected_face_count=0,
            attempt_count=1,
        )
        no_face_photo.ai_status = AIProcessingStatus.COMPLETED
        no_face_photo.save(update_fields=["ai_status", "updated_at"])
        face_one = self.add_face(photo_one, ordinal=0)
        face_two = self.add_face(photo_one, ordinal=1)
        face_three = self.add_face(photo_two)
        first_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            cover_face=face_one,
        )
        second_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            display_name="A named guest",
            cover_face=face_three,
        )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=first_group,
            face=face_one,
        )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=second_group,
            face=face_three,
        )

        overview = self.client.get(
            reverse("ai_processing:event-people-list", args=[self.event.pk]),
            {"page_size": 20, "ordering": "name"},
        )
        self.assertEqual(overview.status_code, status.HTTP_200_OK)
        self.assertEqual(overview.data["count"], 2)
        self.assertEqual(overview.data["stats"]["detected_faces"], 3)
        self.assertEqual(overview.data["stats"]["people"], 2)
        self.assertEqual(overview.data["stats"]["unassigned_faces"], 1)
        self.assertEqual(overview.data["stats"]["needs_review"], 2)
        first_group_response = next(
            item for item in overview.data["results"]
            if item["id"] == str(first_group.pk)
        )
        self.assertEqual(first_group_response["person_name"], "Person 1")
        self.assertNotIn("encrypted_embedding", str(overview.data))
        default_name_search = self.client.get(
            reverse("ai_processing:event-people-list", args=[self.event.pk]),
            {"search": "Person 1"},
        )
        self.assertEqual(default_name_search.data["count"], 1)

        detail = self.client.get(
            reverse(
                "ai_processing:person-group-detail",
                args=[self.event.pk, first_group.pk],
            )
        )
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["face_count"], 1)
        self.assertEqual(detail.data["photo_count"], 1)

        group_photos = self.client.get(
            reverse(
                "ai_processing:person-group-photos",
                args=[self.event.pk, first_group.pk],
            )
        )
        self.assertEqual(group_photos.status_code, status.HTTP_200_OK)
        self.assertEqual(group_photos.data["count"], 1)
        self.assertEqual(len(group_photos.data["results"][0]["faces"]), 2)
        self.assertTrue(group_photos.data["results"][0]["image_url"].endswith("/file/"))
        self.assertNotIn("encrypted_embedding", str(group_photos.data))
        photo_detail = self.client.get(
            reverse(
                "ai_processing:event-people-photo",
                args=[self.event.pk, photo_one.pk],
            )
        )
        self.assertEqual(photo_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(len(photo_detail.data["faces"]), 2)
        self.assertNotIn("encrypted_embedding", str(photo_detail.data))

        unassigned = self.client.get(
            reverse(
                "ai_processing:event-people-unassigned",
                args=[self.event.pk],
            )
        )
        self.assertEqual(unassigned.status_code, status.HTTP_200_OK)
        self.assertEqual(unassigned.data["count"], 1)
        self.assertEqual(str(unassigned.data["results"][0]["id"]), str(face_two.pk))
        self.assertEqual(
            unassigned.data["photos_without_faces"]["count"],
            1,
        )
        self.assertEqual(
            unassigned.data["photos_without_faces"]["results"][0]["original_filename"],
            "no-face.jpg",
        )

        bulk = self.client.post(
            reverse("ai_processing:event-people-bulk", args=[self.event.pk]),
            {
                "group_ids": [str(first_group.pk), str(second_group.pk)],
                "action": "confirm",
            },
            format="json",
        )
        self.assertEqual(bulk.status_code, status.HTTP_200_OK)
        self.assertEqual(bulk.data["updated"], 2)
        first_group.refresh_from_db()
        self.assertTrue(first_group.is_confirmed)
        hide = self.client.post(
            reverse("ai_processing:event-people-bulk", args=[self.event.pk]),
            {
                "group_ids": [str(first_group.pk)],
                "action": "hide",
            },
            format="json",
        )
        self.assertEqual(hide.status_code, status.HTTP_200_OK)
        first_group.refresh_from_db()
        self.assertTrue(first_group.is_hidden)
        restore = self.client.post(
            reverse("ai_processing:event-people-bulk", args=[self.event.pk]),
            {
                "group_ids": [str(first_group.pk)],
                "action": "restore",
            },
            format="json",
        )
        self.assertEqual(restore.status_code, status.HTTP_200_OK)
        first_group.refresh_from_db()
        self.assertFalse(first_group.is_hidden)

        leave_for_review = self.client.patch(
            reverse(
                "ai_processing:person-group-detail",
                args=[self.event.pk, first_group.pk],
            ),
            {"is_confirmed": False},
            format="json",
        )
        self.assertEqual(leave_for_review.status_code, status.HTTP_200_OK)
        self.assertEqual(leave_for_review.data["review_status"], "review")

    def test_people_assign_move_remove_and_group_updates_keep_counts_scoped(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        photo = self.create_photo()
        face_one = self.add_face(photo, ordinal=0)
        face_two = self.add_face(photo, ordinal=1)
        first_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            cover_face=face_one,
        )
        second_group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
        )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=first_group,
            face=face_one,
        )

        assign = self.client.post(
            reverse("ai_processing:event-people-assign", args=[self.event.pk]),
            {
                "detected_face_ids": [str(face_two.pk)],
                "group_id": str(second_group.pk),
            },
            format="json",
        )
        self.assertEqual(assign.status_code, status.HTTP_200_OK, assign.data)
        self.assertEqual(PersonGroupFace.objects.get(face=face_two).group_id, second_group.pk)

        move = self.client.post(
            reverse(
                "ai_processing:person-group-face",
                args=[self.event.pk, second_group.pk, face_one.pk],
            ),
            {},
            format="json",
        )
        self.assertEqual(move.status_code, status.HTTP_200_OK)
        first_group.refresh_from_db()
        self.assertIsNone(first_group.cover_face_id)
        self.assertEqual(first_group.face_assignments.count(), 0)
        self.assertEqual(second_group.face_assignments.count(), 2)

        remove = self.client.delete(
            reverse(
                "ai_processing:person-group-face",
                args=[self.event.pk, second_group.pk, face_one.pk],
            )
        )
        self.assertEqual(remove.status_code, status.HTTP_204_NO_CONTENT)
        self.assertTrue(DetectedFace.objects.filter(pk=face_one.pk).exists())
        self.assertEqual(PersonGroupFace.objects.filter(face=face_one).count(), 0)
        self.assertEqual(second_group.face_assignments.count(), 1)

        other_face = self.add_face(self.create_photo(event=self.other_event))
        denied_cross_event = self.client.post(
            reverse("ai_processing:event-people-assign", args=[self.event.pk]),
            {"detected_face_ids": [str(other_face.pk)], "group_id": str(second_group.pk)},
            format="json",
        )
        self.assertEqual(denied_cross_event.status_code, status.HTTP_400_BAD_REQUEST)

    def test_people_management_requires_active_membership_and_management_role(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
        )
        self.client.force_authenticate(self.editor)
        readable = self.client.get(
            reverse("ai_processing:event-people-list", args=[self.event.pk])
        )
        denied = self.client.patch(
            reverse(
                "ai_processing:person-group-detail",
                args=[self.event.pk, group.pk],
            ),
            {"is_confirmed": True},
            format="json",
        )
        self.assertEqual(readable.status_code, status.HTTP_200_OK)
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.other_owner)
        hidden_tenant = self.client.get(
            reverse(
                "ai_processing:person-group-detail",
                args=[self.event.pk, group.pk],
            )
        )
        self.assertEqual(hidden_tenant.status_code, status.HTTP_404_NOT_FOUND)

    def test_consent_withdrawal_removes_face_data_and_disables_future_processing(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        photo = self.create_photo()
        face = self.add_face(photo)
        group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
        )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=group,
            face=face,
        )

        response = self.client.delete(self.consent_endpoint)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["biometric_data_removed"])
        self.assertFalse(DetectedFace.objects.filter(event=self.event).exists())
        self.assertFalse(PersonGroup.objects.filter(event=self.event).exists())
        self.assertFalse(self.event.settings.face_processing_enabled)
        photo.refresh_from_db()
        self.assertEqual(photo.ai_status, AIProcessingStatus.DISABLED)
        consent = EventFaceConsent.objects.get(event=self.event)
        self.assertIsNotNone(consent.revoked_at)

    def test_archiving_media_removes_face_derivatives_and_allows_clean_restore(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        photo = self.create_photo()
        face = self.add_face(photo)
        group = PersonGroup.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            cover_face=face,
        )
        PersonGroupFace.objects.create(
            studio=self.studio,
            event=self.event,
            group=group,
            face=face,
        )
        job = FaceProcessingJob.objects.create(
            studio=self.studio,
            event=self.event,
            pipeline_version="yunet-2023mar+sface-2021dec-v1",
            total_photos=1,
            completed_photos=1,
            detected_faces=1,
            status=FaceJobStatus.COMPLETED,
        )
        item = FaceProcessingJobPhoto.objects.create(
            job=job,
            photo=photo,
            pipeline_version=job.pipeline_version,
            status=FaceJobPhotoStatus.COMPLETED,
            detected_face_count=1,
        )
        photo.ai_status = AIProcessingStatus.COMPLETED
        photo.faces_detected_count = 1
        photo.save(update_fields=["ai_status", "faces_detected_count", "updated_at"])

        archive = self.client.delete(
            reverse(
                "galleries:event-media-detail",
                args=[self.event.pk, photo.pk],
            )
        )

        self.assertEqual(archive.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(DetectedFace.objects.filter(pk=face.pk).exists())
        self.assertFalse(PersonGroup.objects.filter(pk=group.pk).exists())
        item.refresh_from_db()
        self.assertEqual(item.status, FaceJobPhotoStatus.CANCELLED)
        self.assertEqual(item.detected_face_count, 0)
        photo.refresh_from_db()
        self.assertEqual(photo.ai_status, AIProcessingStatus.DISABLED)

        restore = self.client.post(
            reverse(
                "galleries:event-media-restore",
                args=[self.event.pk, photo.pk],
            )
        )
        self.assertEqual(restore.status_code, status.HTTP_200_OK)
        new_job, queued = queue_event_photos(self.event, self.owner)
        self.assertEqual(queued, 1)
        self.assertNotEqual(new_job.pk, job.pk)
        job.refresh_from_db()
        self.assertEqual(job.total_photos, 0)
        self.assertEqual(new_job.photo_items.get().status, FaceJobPhotoStatus.QUEUED)

    def test_archive_during_inference_prevents_face_records_from_being_saved(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        photo = self.create_photo()
        job, queued = queue_event_photos(self.event, self.owner)
        self.assertEqual(queued, 1)
        encrypted = encrypt_embedding([1.0] + [0.0] * 127)
        fake_detection = [
            {
                "bbox": [10, 10, 80, 90],
                "confidence": 0.99,
                "encrypted_embedding": encrypted,
            }
        ]

        def archive_while_processing(current_photo):
            Photo.objects.filter(pk=current_photo.pk).update(is_deleted=True)
            archive_photo_face_data(self.event, [current_photo.pk])
            return fake_detection

        with patch(
            "ai_processing.services._detect_faces",
            side_effect=archive_while_processing,
        ):
            process_face_job(job.pk)

        self.assertFalse(DetectedFace.objects.filter(photo=photo).exists())
        item = FaceProcessingJobPhoto.objects.get(photo=photo)
        self.assertEqual(item.status, FaceJobPhotoStatus.CANCELLED)
        photo.refresh_from_db()
        self.assertEqual(photo.ai_status, AIProcessingStatus.DISABLED)

    def test_expired_face_data_is_purged_after_configured_retention(self):
        self.event.event_date = date.today() - timedelta(days=120)
        self.event.save(update_fields=["event_date", "updated_at"])
        photo = self.create_photo()
        self.add_face(photo)

        purged = purge_expired_face_data()

        self.assertEqual(purged, [(self.event.pk, 1)])
        self.assertFalse(DetectedFace.objects.filter(event=self.event).exists())
        photo.refresh_from_db()
        self.assertEqual(photo.ai_status, AIProcessingStatus.DISABLED)

    def test_face_preview_is_authenticated_and_tenant_scoped(self):
        self.client.force_authenticate(self.owner)
        self.enable_consent()
        photo = self.create_photo()
        face = self.add_face(photo)
        preview_url = reverse(
            "ai_processing:event-face-preview",
            args=[self.event.pk, face.pk],
        )
        self.client.force_authenticate(user=None)
        response = self.client.get(preview_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(self.owner)
        response = self.client.get(preview_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["Content-Type"], "image/jpeg")

        self.client.force_authenticate(self.other_owner)
        denied = self.client.get(preview_url)
        self.assertEqual(denied.status_code, status.HTTP_404_NOT_FOUND)

    def test_real_local_yunet_model_runs_on_a_valid_image(self):
        from ai_processing.services import _detect_faces

        photo = self.create_photo()
        detections = _detect_faces(photo)

        self.assertIsInstance(detections, list)
        for detection in detections:
            self.assertNotIn("embedding", detection)
            self.assertTrue(detection["encrypted_embedding"])
