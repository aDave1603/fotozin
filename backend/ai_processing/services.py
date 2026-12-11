"""Consent-gated local YuNet/SFace processing and event-isolated grouping."""

import json
import logging
from datetime import datetime, time, timedelta, timezone as datetime_timezone
from functools import lru_cache

import cv2
import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from events.models import EventSettings
from galleries.models import AIProcessingStatus, MediaType, Photo

from ai_processing.models import (
    DetectedFace,
    EventFaceConsent,
    FaceJobPhotoStatus,
    FaceJobStatus,
    FaceProcessingJob,
    FaceProcessingJobPhoto,
    PersonGroup,
    PersonGroupFace,
    PersonGroupAuditLog,
)
from subscriptions.usage import (
    SubscriptionLimitExceeded,
    reserve_ai_processing_usage,
)


logger = logging.getLogger(__name__)


class FaceProcessingError(Exception):
    """A safe, user-reportable face processing failure."""


class AIConfigurationError(FaceProcessingError):
    """The local model or encryption configuration is incomplete."""


class ConsentWithdrawn(FaceProcessingError):
    """Processing was disabled or the event attestation was withdrawn."""


class MediaNoLongerEligible(FaceProcessingError):
    """The source media was archived while face inference was running."""


class JobItemReassigned(Exception):
    """A concurrently cancelled or re-queued item no longer belongs to this job."""


def _fernet():
    key = settings.AI_EMBEDDING_ENCRYPTION_KEY
    if not key:
        raise AIConfigurationError(
            "AI_EMBEDDING_ENCRYPTION_KEY is missing. Add a generated Fernet key "
            "to backend/.env (not .env.example), then restart the Django API."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise AIConfigurationError(
            "AI_EMBEDDING_ENCRYPTION_KEY must be a valid Fernet key."
        ) from exc


def assert_ai_configuration(require_models=True):
    _fernet()
    if require_models:
        missing = [
            str(path)
            for path in (settings.AI_YUNET_MODEL_PATH, settings.AI_SFACE_MODEL_PATH)
            if not path.is_file()
        ]
        if missing:
            raise AIConfigurationError(
                "Face processing model files are missing. Run "
                "`python manage.py download_face_models`."
            )


def encrypt_embedding(embedding):
    values = np.asarray(embedding, dtype=np.float32).reshape(-1)
    if values.size == 0 or not np.isfinite(values).all():
        raise FaceProcessingError("The face model returned an invalid embedding.")
    payload = json.dumps(values.tolist(), separators=(",", ":"), allow_nan=False)
    return _fernet().encrypt(payload.encode("utf-8")).decode("ascii")


def decrypt_embedding(encrypted_embedding):
    try:
        payload = _fernet().decrypt(encrypted_embedding.encode("ascii"))
        values = np.asarray(json.loads(payload.decode("utf-8")), dtype=np.float32)
    except (InvalidToken, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise FaceProcessingError(
            "An encrypted face feature could not be read; check the configured key."
        ) from exc
    if values.ndim != 1 or values.size == 0 or not np.isfinite(values).all():
        raise FaceProcessingError("An encrypted face feature is invalid.")
    return values


def has_active_consent(event_id):
    return EventFaceConsent.objects.filter(
        event_id=event_id,
        revoked_at__isnull=True,
    ).exists()


def event_processing_enabled(event_id):
    return (
        EventSettings.objects.filter(
            event_id=event_id,
            face_processing_enabled=True,
        ).exists()
        and has_active_consent(event_id)
    )


def _queue_photos(
    event,
    photos,
    created_by=None,
    upload_batch=None,
    retry_no_faces=False,
):
    if not event_processing_enabled(event.pk):
        return None, 0

    pipeline_version = settings.AI_FACE_MODEL_VERSION
    photos = list(
        photos.filter(
            event_id=event.pk,
            studio_id=event.studio_id,
            media_type=MediaType.IMAGE,
            is_deleted=False,
        ).order_by("created_at", "pk")
    )
    if not photos:
        return None, 0

    with transaction.atomic():
        records = {
            item.photo_id: item
            for item in FaceProcessingJobPhoto.objects.select_for_update().filter(
                photo_id__in=[photo.pk for photo in photos],
                pipeline_version=pipeline_version,
            )
        }
        queueable = [
            photo
            for photo in photos
            if (
                photo.pk not in records
                or records[photo.pk].status
                in (
                    FaceJobPhotoStatus.FAILED,
                    FaceJobPhotoStatus.CANCELLED,
                    FaceJobPhotoStatus.EXPIRED,
                )
                or (
                    retry_no_faces
                    and records[photo.pk].status == FaceJobPhotoStatus.COMPLETED
                    and records[photo.pk].detected_face_count == 0
                    and records[photo.pk].attempt_count < 2
                )
            )
        ]
        if not queueable:
            return None, 0
        try:
            usage_records = reserve_ai_processing_usage(event.studio, queueable)
        except SubscriptionLimitExceeded as exc:
            raise FaceProcessingError(str(exc)) from exc

        job = (
            FaceProcessingJob.objects.select_for_update()
            .filter(
                studio=event.studio,
                event=event,
                upload_batch=upload_batch,
                pipeline_version=pipeline_version,
                status=FaceJobStatus.QUEUED,
            )
            .order_by("created_at")
            .first()
        )
        if job:
            job.total_photos += len(queueable)
            job.save(update_fields=["total_photos", "updated_at"])
        else:
            job = FaceProcessingJob.objects.create(
                studio=event.studio,
                event=event,
                upload_batch=upload_batch,
                created_by=created_by,
                pipeline_version=pipeline_version,
                total_photos=len(queueable),
            )
        previous_job_counts = {}
        for photo in queueable:
            item = records.get(photo.pk)
            if item:
                if item.job_id != job.pk:
                    previous_job_counts[item.job_id] = (
                        previous_job_counts.get(item.job_id, 0) + 1
                    )
                item.job = job
                item.status = FaceJobPhotoStatus.QUEUED
                item.error_message = ""
                item.started_at = None
                item.completed_at = None
                item.usage_record = usage_records[photo.pk]
                item.save(
                    update_fields=[
                        "job",
                        "usage_record",
                        "status",
                        "error_message",
                        "started_at",
                        "completed_at",
                        "updated_at",
                    ]
                )
            else:
                FaceProcessingJobPhoto.objects.create(
                    job=job,
                    photo=photo,
                    pipeline_version=pipeline_version,
                    usage_record=usage_records[photo.pk],
                )
            Photo.objects.filter(pk=photo.pk).update(
                ai_status=AIProcessingStatus.PENDING
            )
        for previous_job_id, moved_count in previous_job_counts.items():
            previous_job = FaceProcessingJob.objects.get(pk=previous_job_id)
            previous_job.total_photos = max(
                previous_job.total_photos - moved_count,
                0,
            )
            previous_job.save(
                update_fields=["total_photos", "updated_at"]
            )
            _refresh_job_counters(previous_job_id)
        return job, len(queueable)


def queue_uploaded_photo(photo, upload_batch=None, created_by=None):
    photo.refresh_from_db(fields=["event_id", "studio_id", "media_type", "is_deleted"])
    return _queue_photos(
        photo.event,
        Photo.objects.filter(pk=photo.pk),
        created_by=created_by,
        upload_batch=upload_batch,
    )


def queue_event_photos(event, created_by=None, retry_no_faces=False):
    photos = Photo.objects.filter(event=event)
    if retry_no_faces:
        photos = photos.filter(
            face_processing_records__pipeline_version=settings.AI_FACE_MODEL_VERSION,
            face_processing_records__status=FaceJobPhotoStatus.COMPLETED,
            face_processing_records__detected_face_count=0,
            face_processing_records__attempt_count__lt=2,
        ).distinct()
    return _queue_photos(
        event,
        photos,
        created_by=created_by,
        retry_no_faces=retry_no_faces,
    )


@lru_cache(maxsize=1)
def _load_models():
    assert_ai_configuration()
    try:
        cv2.setNumThreads(1)
        detector = cv2.FaceDetectorYN.create(
            str(settings.AI_YUNET_MODEL_PATH),
            "",
            (320, 320),
            settings.AI_FACE_DETECTOR_THRESHOLD,
            0.3,
            5000,
        )
        recognizer = cv2.FaceRecognizerSF.create(
            str(settings.AI_SFACE_MODEL_PATH),
            "",
        )
    except cv2.error as exc:
        raise AIConfigurationError(
            "OpenCV could not load the configured YuNet/SFace model files."
        ) from exc
    return detector, recognizer


def _detect_faces(photo):
    detector, recognizer = _load_models()
    with photo.image_file.open("rb") as source:
        image_bytes = source.read(settings.MEDIA_IMAGE_MAX_BYTES + 1)
    if len(image_bytes) > settings.MEDIA_IMAGE_MAX_BYTES:
        raise FaceProcessingError("The image exceeds the configured processing limit.")
    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise FaceProcessingError("The image could not be decoded.")
    height, width = image.shape[:2]
    detector.setInputSize((width, height))
    _, detections = detector.detect(image)
    results = []
    if detections is None:
        return results
    for row in detections:
        x, y, box_width, box_height = (float(value) for value in row[:4])
        confidence = float(row[14])
        if box_width <= 0 or box_height <= 0:
            continue
        aligned = recognizer.alignCrop(image, row)
        feature = recognizer.feature(aligned).reshape(-1)
        results.append(
            {
                "bbox": [
                    max(0, round(x)),
                    max(0, round(y)),
                    min(width, round(x + box_width)),
                    min(height, round(y + box_height)),
                ],
                "confidence": confidence,
                "encrypted_embedding": encrypt_embedding(feature),
            }
        )
    return results


def _refresh_job_counters(job_id):
    aggregates = FaceProcessingJobPhoto.objects.filter(job_id=job_id).aggregate(
        completed=Count(
            "id",
            filter=Q(status=FaceJobPhotoStatus.COMPLETED),
        ),
        failed=Count(
            "id",
            filter=Q(status=FaceJobPhotoStatus.FAILED),
        ),
        faces=Sum("detected_face_count"),
    )
    FaceProcessingJob.objects.filter(pk=job_id).update(
        completed_photos=aggregates["completed"] or 0,
        failed_photos=aggregates["failed"] or 0,
        detected_faces=aggregates["faces"] or 0,
    )


def _cancel_job(job, message):
    FaceProcessingJobPhoto.objects.filter(
        job=job,
        status__in=[
            FaceJobPhotoStatus.QUEUED,
            FaceJobPhotoStatus.PROCESSING,
        ],
    ).update(
        status=FaceJobPhotoStatus.CANCELLED,
        error_message=message,
        completed_at=timezone.now(),
    )
    Photo.objects.filter(
        face_processing_records__job=job,
        face_processing_records__status=FaceJobPhotoStatus.CANCELLED,
    ).update(ai_status=AIProcessingStatus.DISABLED)
    job.status = FaceJobStatus.CANCELLED
    job.error_message = message
    job.completed_at = timezone.now()
    job.save(
        update_fields=["status", "error_message", "completed_at", "updated_at"]
    )


def archive_photo_face_data(event, photo_ids):
    """Remove biometric derivatives when media is archived; the original is retained."""
    photo_ids = list(
        Photo.objects.filter(
            event=event,
            pk__in=photo_ids,
            is_deleted=True,
        ).values_list("pk", flat=True)
    )
    if not photo_ids:
        return 0
    with transaction.atomic():
        job_ids = list(
            FaceProcessingJobPhoto.objects.filter(
                photo_id__in=photo_ids
            ).values_list("job_id", flat=True).distinct()
        )
        FaceProcessingJobPhoto.objects.filter(
            photo_id__in=photo_ids,
        ).update(
            status=FaceJobPhotoStatus.CANCELLED,
            error_message="Source media was archived.",
            detected_face_count=0,
            completed_at=timezone.now(),
        )
        DetectedFace.objects.filter(photo_id__in=photo_ids).delete()
        Photo.objects.filter(pk__in=photo_ids).update(
            ai_status=AIProcessingStatus.DISABLED,
            faces_detected_count=0,
        )
        groups = PersonGroup.objects.filter(
            event=event,
            face_assignments__isnull=True,
        ).distinct()
        groups.delete()
        for group in PersonGroup.objects.filter(
            event=event,
            cover_face__isnull=True,
        ):
            replacement = (
                PersonGroupFace.objects.filter(group=group)
                .select_related("face")
                .order_by("-face__confidence")
                .first()
            )
            if replacement:
                group.cover_face = replacement.face
                group.save(update_fields=["cover_face", "updated_at"])
        for job_id in job_ids:
            _refresh_job_counters(job_id)
    return len(photo_ids)


def _recluster_event(event, pipeline_version):
    faces = list(
        DetectedFace.objects.filter(
            event=event,
            pipeline_version=pipeline_version,
        ).order_by("-confidence", "created_at", "pk")
    )
    if not faces:
        PersonGroup.objects.filter(
            event=event,
            pipeline_version=pipeline_version,
            is_confirmed=False,
        ).delete()
        return

    fixed_assignments = list(
        PersonGroupFace.objects.filter(
            event=event,
            group__is_confirmed=True,
            face__pipeline_version=pipeline_version,
        ).select_related("group", "face")
    )
    fixed_face_ids = {assignment.face_id for assignment in fixed_assignments}
    fixed_by_group = {}
    for assignment in fixed_assignments:
        fixed_by_group.setdefault(assignment.group_id, []).append(assignment.face)
    clusters = []
    for group in PersonGroup.objects.filter(
        event=event,
        pipeline_version=pipeline_version,
        is_confirmed=True,
    ):
        members = []
        for face in fixed_by_group.get(group.pk, []):
            vector = decrypt_embedding(face.encrypted_embedding)
            norm = float(np.linalg.norm(vector))
            if norm and np.isfinite(norm):
                members.append((face, vector / norm))
        if members:
            clusters.append({"group": group, "members": members})

    PersonGroup.objects.filter(
        event=event,
        pipeline_version=pipeline_version,
        is_confirmed=False,
    ).delete()

    vectors = [
        (face, decrypt_embedding(face.encrypted_embedding))
        for face in faces
        if face.pk not in fixed_face_ids
    ]
    unassigned = []
    threshold = settings.AI_FACE_CLUSTER_SIMILARITY_THRESHOLD
    margin = settings.AI_FACE_CLUSTER_AMBIGUITY_MARGIN
    for face, vector in vectors:
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(norm) or norm == 0:
            unassigned.append(face)
            continue
        normalized = vector / norm
        scores = []
        for index, cluster in enumerate(clusters):
            cluster_vectors = np.vstack(
                [member[1] for member in cluster["members"]]
            )
            scores.append((float(np.min(cluster_vectors @ normalized)), index))
        scores.sort(reverse=True)
        if scores and scores[0][0] >= threshold:
            if len(scores) > 1 and scores[0][0] - scores[1][0] < margin:
                unassigned.append(face)
            else:
                clusters[scores[0][1]]["members"].append((face, normalized))
        else:
            clusters.append(
                {
                    "group": None,
                    "members": [(face, normalized)],
                }
            )

    for cluster in clusters:
        group = cluster["group"]
        members = [member[0] for member in cluster["members"]]
        if group is None:
            group = PersonGroup.objects.create(
                studio=event.studio,
                event=event,
                pipeline_version=pipeline_version,
            )
            group_members = members
            group.cover_face = max(
                members,
                key=lambda member: member.confidence,
            )
            group.save(update_fields=["cover_face", "updated_at"])
        else:
            group_members = [
                face for face in members if face.pk not in fixed_face_ids
            ]
        if group_members:
            PersonGroupFace.objects.bulk_create(
                [
                    PersonGroupFace(
                        studio=event.studio,
                        event=event,
                        group=group,
                        face=face,
                    )
                    for face in group_members
                ]
            )

    if unassigned:
        logger.info(
            "Left %s ambiguous face detections unassigned for event %s",
            len(unassigned),
            event.pk,
        )


def process_face_job(job_id):
    """Claim and process one queued job; one management worker runs this serially."""
    claimed = FaceProcessingJob.objects.filter(
        pk=job_id,
        status=FaceJobStatus.QUEUED,
    ).update(
        status=FaceJobStatus.PROCESSING,
        started_at=timezone.now(),
        error_message="",
    )
    if not claimed:
        return False
    job = FaceProcessingJob.objects.select_related("event").get(pk=job_id)
    if not event_processing_enabled(job.event_id):
        _cancel_job(job, "Face processing is disabled or consent is not active.")
        return True

    for item in job.photo_items.filter(status=FaceJobPhotoStatus.QUEUED):
        job.refresh_from_db(fields=["cancel_requested", "status"])
        if (
            job.cancel_requested
            or job.status == FaceJobStatus.CANCELLED
            or not event_processing_enabled(job.event_id)
        ):
            _cancel_job(job, "Face processing was cancelled or consent was withdrawn.")
            return True
        photo = item.photo
        if photo.is_deleted or photo.media_type != MediaType.IMAGE:
            item.status = FaceJobPhotoStatus.CANCELLED
            item.error_message = "The media is no longer eligible for processing."
            item.completed_at = timezone.now()
            item.save(
                update_fields=["status", "error_message", "completed_at", "updated_at"]
            )
            continue

        item.status = FaceJobPhotoStatus.PROCESSING
        item.started_at = timezone.now()
        item.attempt_count += 1
        item.save(
            update_fields=[
                "status",
                "started_at",
                "attempt_count",
                "updated_at",
            ]
        )
        Photo.objects.filter(pk=photo.pk).update(
            ai_status=AIProcessingStatus.PROCESSING
        )
        try:
            detected = _detect_faces(photo)
            with transaction.atomic():
                job.refresh_from_db(fields=["cancel_requested", "status"])
                if (
                    job.cancel_requested
                    or job.status == FaceJobStatus.CANCELLED
                    or not event_processing_enabled(job.event_id)
                ):
                    raise ConsentWithdrawn(
                        "Face processing was cancelled or consent was withdrawn."
                    )
                current_item = FaceProcessingJobPhoto.objects.select_for_update().get(
                    pk=item.pk
                )
                if (
                    current_item.job_id != job.pk
                    or current_item.status != FaceJobPhotoStatus.PROCESSING
                ):
                    raise JobItemReassigned
                current_photo = Photo.objects.select_for_update().get(pk=photo.pk)
                if current_photo.is_deleted:
                    raise MediaNoLongerEligible(
                        "The source media was archived during processing."
                    )
                DetectedFace.objects.filter(
                    photo=photo,
                    pipeline_version=item.pipeline_version,
                ).delete()
                DetectedFace.objects.bulk_create(
                    [
                        DetectedFace(
                            studio_id=photo.studio_id,
                            event_id=photo.event_id,
                            photo=photo,
                            job_photo=current_item,
                            pipeline_version=current_item.pipeline_version,
                            ordinal=index,
                            bbox=face["bbox"],
                            confidence=face["confidence"],
                            encrypted_embedding=face["encrypted_embedding"],
                        )
                        for index, face in enumerate(detected)
                    ]
                )
                current_item.status = FaceJobPhotoStatus.COMPLETED
                current_item.detected_face_count = len(detected)
                current_item.error_message = ""
                current_item.completed_at = timezone.now()
                current_item.save(
                    update_fields=[
                        "status",
                        "detected_face_count",
                        "error_message",
                        "completed_at",
                        "updated_at",
                    ]
                )
                if current_item.usage_record_id:
                    current_item.usage_record.faces_processed = len(detected)
                    current_item.usage_record.processed_at = timezone.now()
                    current_item.usage_record.save(
                        update_fields=["faces_processed", "processed_at", "updated_at"]
                    )
                Photo.objects.filter(pk=photo.pk).update(
                    ai_status=AIProcessingStatus.COMPLETED,
                    faces_detected_count=len(detected),
                )
        except ConsentWithdrawn:
            _cancel_job(job, "Face processing was cancelled or consent was withdrawn.")
            return True
        except JobItemReassigned:
            continue
        except MediaNoLongerEligible as exc:
            FaceProcessingJobPhoto.objects.filter(
                pk=item.pk,
                job=job,
                status=FaceJobPhotoStatus.PROCESSING,
            ).update(
                status=FaceJobPhotoStatus.CANCELLED,
                error_message=str(exc),
                completed_at=timezone.now(),
            )
            Photo.objects.filter(pk=photo.pk, is_deleted=True).update(
                ai_status=AIProcessingStatus.DISABLED,
                faces_detected_count=0,
            )
            _refresh_job_counters(job.pk)
        except (FaceProcessingError, OSError, cv2.error) as exc:
            logger.exception(
                "Face processing failed for media %s in job %s",
                photo.pk,
                job.pk,
            )
            item.status = FaceJobPhotoStatus.FAILED
            item.error_message = (
                str(exc)
                if isinstance(exc, FaceProcessingError)
                else "The image could not be processed by the configured model."
            )
            item.completed_at = timezone.now()
            item.save(
                update_fields=[
                    "status",
                    "error_message",
                    "completed_at",
                    "updated_at",
                ]
            )
            Photo.objects.filter(pk=photo.pk).update(
                ai_status=AIProcessingStatus.FAILED
            )
        _refresh_job_counters(job.pk)

    job.refresh_from_db()
    if job.cancel_requested or not event_processing_enabled(job.event_id):
        _cancel_job(job, "Face processing was cancelled or consent was withdrawn.")
        return True
    try:
        _recluster_event(job.event, job.pipeline_version)
    except FaceProcessingError as exc:
        logger.exception("Could not group detected faces for event %s", job.event_id)
        job.status = FaceJobStatus.FAILED
        job.error_message = str(exc)
    else:
        if job.failed_photos and job.completed_photos:
            job.status = FaceJobStatus.PARTIALLY_FAILED
            job.error_message = "One or more images failed; retry them from this job."
        elif job.failed_photos:
            job.status = FaceJobStatus.FAILED
            job.error_message = "All images failed; review the per-image errors."
        else:
            job.status = FaceJobStatus.COMPLETED
            job.error_message = ""
    job.completed_at = timezone.now()
    job.save(
        update_fields=[
            "status",
            "error_message",
            "completed_at",
            "updated_at",
        ]
    )
    _refresh_job_counters(job.pk)
    return True


def retry_failed_job(job):
    if job.status not in (
        FaceJobStatus.FAILED,
        FaceJobStatus.PARTIALLY_FAILED,
    ):
        return None, 0
    with transaction.atomic():
        failed_items = job.photo_items.filter(
            status=FaceJobPhotoStatus.FAILED,
            photo__is_deleted=False,
            photo__media_type=MediaType.IMAGE,
        )
        failed_photo_ids = list(
            failed_items.values_list("photo_id", flat=True)
        )
        if not failed_photo_ids:
            return None, 0
        failed_items.update(
            status=FaceJobPhotoStatus.QUEUED,
            error_message="",
            started_at=None,
            completed_at=None,
        )
        Photo.objects.filter(pk__in=failed_photo_ids).update(
            ai_status=AIProcessingStatus.PENDING
        )
        job.status = FaceJobStatus.QUEUED
        job.failed_photos = 0
        job.completed_at = None
        job.error_message = ""
        job.save(
            update_fields=[
                "status",
                "failed_photos",
                "completed_at",
                "error_message",
                "updated_at",
            ]
        )
        return job, len(failed_photo_ids)


def request_job_cancellation(job):
    if job.status == FaceJobStatus.QUEUED:
        _cancel_job(job, "Cancelled by an authorized studio member.")
    elif job.status == FaceJobStatus.PROCESSING:
        job.cancel_requested = True
        job.save(update_fields=["cancel_requested", "updated_at"])
    elif job.status not in (FaceJobStatus.CANCELLED,):
        raise FaceProcessingError("Only queued or processing jobs can be cancelled.")


def record_group_change(event, actor, action, summary):
    PersonGroupAuditLog.objects.create(
        studio=event.studio,
        event=event,
        actor=actor,
        action=action,
        summary=summary[:255],
    )


def purge_expired_face_data(now=None):
    """Purge biometric features after the configured retention window."""
    from events.models import Event

    now = now or timezone.now()
    retention = timedelta(days=settings.AI_FACE_RETENTION_DAYS)
    purged_events = []
    for event in Event.objects.select_related("settings").iterator():
        expiry = getattr(getattr(event, "settings", None), "expiry_date", None)
        if expiry:
            retention_origin = expiry
        elif event.event_date:
            retention_origin = timezone.make_aware(
                datetime.combine(event.event_date, time.min),
                datetime_timezone.utc,
            )
        else:
            last_job = event.face_processing_jobs.filter(
                completed_at__isnull=False
            ).order_by("-completed_at").first()
            retention_origin = last_job.completed_at if last_job else None
        if not retention_origin or retention_origin + retention > now:
            continue
        with transaction.atomic():
            faces = DetectedFace.objects.filter(event=event)
            count = faces.count()
            PersonGroupFace.objects.filter(event=event).delete()
            PersonGroup.objects.filter(event=event).delete()
            faces.delete()
            FaceProcessingJobPhoto.objects.filter(job__event=event).delete()
            FaceProcessingJob.objects.filter(event=event).update(
                detected_faces=0,
                status=FaceJobStatus.CANCELLED,
                error_message="Biometric data was removed under the retention policy.",
            )
            Photo.objects.filter(event=event).update(
                ai_status=AIProcessingStatus.DISABLED,
                faces_detected_count=0,
            )
            purged_events.append((event.pk, count))
    return purged_events


def job_overview(event):
    return {
        "total": Photo.objects.filter(
            event=event,
            is_deleted=False,
            media_type=MediaType.IMAGE,
        ).count(),
        "processed": Photo.objects.filter(
            event=event,
            is_deleted=False,
            media_type=MediaType.IMAGE,
            ai_status=AIProcessingStatus.COMPLETED,
        ).count(),
        "pending": Photo.objects.filter(
            event=event,
            is_deleted=False,
            media_type=MediaType.IMAGE,
            ai_status__in=[
                AIProcessingStatus.PENDING,
                AIProcessingStatus.PROCESSING,
            ],
        ).count(),
        "failed": Photo.objects.filter(
            event=event,
            is_deleted=False,
            media_type=MediaType.IMAGE,
            ai_status=AIProcessingStatus.FAILED,
        ).count(),
        "groups": PersonGroup.objects.filter(
            event=event,
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
        ).count(),
        "unassigned_faces": DetectedFace.objects.filter(
            event=event,
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
            group_assignments__isnull=True,
        ).count(),
    }
