"""Tenant-scoped private media upload, management, and delivery APIs."""

import logging
import os
import uuid
from urllib.parse import urlencode

import numpy as np
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from ai_processing.face_previews import FacePreviewError, render_face_preview
from ai_processing.models import (
    EventFaceConsent,
    PersonGroup,
    PersonGroupFace,
)
from ai_processing.services import decrypt_embedding
from events.models import Event, EventStatus
from events.public_access import gallery_access_from_request
from events.permissions import (
    EVENT_EDIT_ROLES,
    EVENT_MANAGEMENT_ROLES,
    accessible_events,
    has_event_role,
)
from galleries.media_processing import (
    MediaUploadError,
    generate_video_thumbnail,
    inspect_uploaded_media,
)
from galleries.models import (
    DownloadLog,
    MediaProcessingStatus,
    MediaType,
    Photo,
    UploadBatch,
    UploadBatchFile,
    UploadBatchFileStatus,
    UploadBatchStatus,
)
from galleries.serializers import (
    MediaAssetSerializer,
    PublicGalleryMediaSerializer,
    PublicPersonGroupSerializer,
    UploadBatchFileSerializer,
    UploadBatchSerializer,
)
from subscriptions.usage import (
    SubscriptionLimitExceeded,
    acquire_studio_quota_lock,
    enforce_upload_limits,
)


logger = logging.getLogger(__name__)


def _event_for_request(request, event_id, roles=None):
    try:
        event = accessible_events(request.user).get(pk=event_id)
    except Event.DoesNotExist as exc:
        raise Http404 from exc
    if roles is not None and not has_event_role(request.user, event, roles):
        raise PermissionDenied("You do not have permission to manage this event's media.")
    return event


def _batch_for_request(request, batch_id, roles=EVENT_EDIT_ROLES):
    try:
        batch = (
            UploadBatch.objects.select_related("event")
            .prefetch_related("files__media_asset")
            .get(pk=batch_id)
        )
    except UploadBatch.DoesNotExist as exc:
        raise Http404 from exc
    event = _event_for_request(request, batch.event_id, roles)
    if event.studio_id != batch.studio_id:
        raise Http404
    return batch


def _safe_original_filename(filename):
    filename = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    filename = "".join(
        character for character in filename if character.isprintable()
    ).strip()
    if not filename or filename in (".", ".."):
        raise MediaUploadError("A valid original filename is required.")
    return filename[:255]


def _refresh_batch_counts(batch):
    counts = batch.files.aggregate(
        successful=Count("id", filter=Q(status=UploadBatchFileStatus.COMPLETED)),
        failed=Count("id", filter=Q(status=UploadBatchFileStatus.FAILED)),
    )
    batch.successful_files = counts["successful"] or 0
    batch.failed_files = counts["failed"] or 0
    batch.save(update_fields=["successful_files", "failed_files", "updated_at"])


def _delete_uncommitted_asset_files(asset):
    if not asset:
        return
    for field in (asset.image_file, asset.thumbnail_file):
        if field and field.name:
            field.storage.delete(field.name)


def _receive_upload(batch_file, uploaded_file):
    batch = batch_file.batch
    asset = None
    try:
        with transaction.atomic():
            studio = acquire_studio_quota_lock(batch.studio_id)
            locked_file = UploadBatchFile.objects.select_for_update().select_related(
                "media_asset"
            ).get(pk=batch_file.pk)
            if locked_file.status == UploadBatchFileStatus.COMPLETED:
                batch_file.status = locked_file.status
                batch_file.media_asset = locked_file.media_asset
                return True, locked_file.media_asset, status.HTTP_201_CREATED

            locked_file.status = UploadBatchFileStatus.UPLOADING
            locked_file.error_message = ""
            locked_file.save(update_fields=["status", "error_message"])
            if batch.status in (
                UploadBatchStatus.COMPLETED,
                UploadBatchStatus.PARTIALLY_FAILED,
                UploadBatchStatus.FAILED,
            ):
                batch.status = UploadBatchStatus.UPLOADING
                batch.completed_at = None
                batch.save(update_fields=["status", "completed_at", "updated_at"])

            original_filename = _safe_original_filename(uploaded_file.name)
            extension = os.path.splitext(original_filename)[1].lower()
            expected_media_type = (
                MediaType.VIDEO
                if extension in (".mp4", ".mov")
                else MediaType.IMAGE
                if extension in (".jpg", ".jpeg", ".png", ".webp")
                else None
            )
            enforce_upload_limits(
                studio,
                uploaded_file.size,
                expected_media_type,
            )
            metadata = inspect_uploaded_media(uploaded_file, original_filename)
            thumbnail = metadata.get("thumbnail")
            derivative_bytes = (
                thumbnail.getbuffer().nbytes if thumbnail is not None else 0
            )
            enforce_upload_limits(
                studio,
                uploaded_file.size,
                metadata["media_type"],
                derivative_bytes=derivative_bytes,
            )
            asset = Photo(
                studio_id=batch.studio_id,
                event_id=batch.event_id,
                uploaded_by_id=batch.uploaded_by_id,
                image_file=uploaded_file,
                original_filename=original_filename,
                file_size_bytes=uploaded_file.size,
                mime_type=metadata["mime_type"],
                media_type=metadata["media_type"],
                width=metadata["width"],
                height=metadata["height"],
                duration=metadata["duration"],
                processing_status=MediaProcessingStatus.COMPLETED,
                ai_status="DISABLED",
            )
            asset.save()
            if thumbnail:
                asset.thumbnail_file.save(
                    f"{asset.pk}.jpg",
                    ContentFile(thumbnail.getvalue()),
                    save=True,
                )
            elif asset.media_type == MediaType.VIDEO:
                generate_video_thumbnail(asset)
                enforce_upload_limits(
                    studio,
                    0,
                    asset.media_type,
                )
            locked_file.media_asset = asset
            locked_file.status = UploadBatchFileStatus.COMPLETED
            locked_file.error_message = ""
            locked_file.save(
                update_fields=["media_asset", "status", "error_message"]
            )
            batch_file.status = locked_file.status
            batch_file.media_asset = asset
            batch_file.error_message = ""
            _refresh_batch_counts(batch)
    except MediaUploadError as exc:
        _delete_uncommitted_asset_files(asset)
        batch_file.status = UploadBatchFileStatus.FAILED
        batch_file.error_message = str(exc)
        batch_file.save(update_fields=["status", "error_message"])
        _refresh_batch_counts(batch)
        return False, str(exc), status.HTTP_400_BAD_REQUEST
    except SubscriptionLimitExceeded as exc:
        _delete_uncommitted_asset_files(asset)
        batch_file.status = UploadBatchFileStatus.FAILED
        batch_file.error_message = str(exc)
        batch_file.save(update_fields=["status", "error_message"])
        _refresh_batch_counts(batch)
        return False, str(exc), status.HTTP_409_CONFLICT
    except Exception:
        _delete_uncommitted_asset_files(asset)
        batch_file.status = UploadBatchFileStatus.FAILED
        batch_file.error_message = "The file could not be stored. Retry the upload."
        batch_file.save(update_fields=["status", "error_message"])
        _refresh_batch_counts(batch)
        logger.exception("Could not save uploaded media for batch %s", batch.pk)
        raise

    return True, asset, status.HTTP_201_CREATED


def _finish_batch(batch):
    pending = batch.files.filter(
        status__in=[
            UploadBatchFileStatus.PENDING,
            UploadBatchFileStatus.UPLOADING,
        ]
    )
    pending.update(
        status=UploadBatchFileStatus.FAILED,
        error_message="Upload was not completed. Retry this file.",
    )
    _refresh_batch_counts(batch)
    if batch.failed_files:
        batch.status = (
            UploadBatchStatus.PARTIALLY_FAILED
            if batch.successful_files
            else UploadBatchStatus.FAILED
        )
    else:
        batch.status = UploadBatchStatus.COMPLETED
    batch.completed_at = timezone.now()
    batch.save(update_fields=["status", "completed_at", "updated_at"])


def _enqueue_face_processing(photo, batch, user):
    from ai_processing.services import FaceProcessingError, queue_uploaded_photo

    try:
        job, queued = queue_uploaded_photo(
            photo,
            upload_batch=batch,
            created_by=user,
        )
    except FaceProcessingError as exc:
        logger.info(
            "Face processing was not queued for media %s: %s",
            photo.pk,
            exc,
        )
        return {"queued_photos": 0, "warning": str(exc)}
    return {
        "queued_photos": queued,
        "job_id": str(job.pk) if job else None,
    }


class EventMediaListView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request, event_id):
        event = _event_for_request(request, event_id)
        assets = Photo.objects.filter(event=event)
        overview = assets.filter(is_deleted=False).aggregate(
            total=Count("id"),
            photos=Count("id", filter=Q(media_type=MediaType.IMAGE)),
            videos=Count("id", filter=Q(media_type=MediaType.VIDEO)),
            storage_used=Sum("file_size_bytes"),
            pending=Count(
                "id",
                filter=Q(processing_status=MediaProcessingStatus.PENDING),
            ),
            failed=Count(
                "id",
                filter=Q(processing_status=MediaProcessingStatus.FAILED),
            ),
        )
        overview["upload_failed"] = UploadBatchFile.objects.filter(
            batch__event=event,
            status=UploadBatchFileStatus.FAILED,
        ).count()
        if request.query_params.get("include_deleted") != "true":
            assets = assets.filter(is_deleted=False)
        media_filter = request.query_params.get("filter", "all")
        if media_filter == "photos":
            assets = assets.filter(media_type=MediaType.IMAGE)
        elif media_filter == "videos":
            assets = assets.filter(media_type=MediaType.VIDEO)
        elif media_filter == "processing":
            assets = assets.filter(
                processing_status__in=[
                    MediaProcessingStatus.PENDING,
                    MediaProcessingStatus.PROCESSING,
                ]
            )
        elif media_filter == "failed":
            assets = assets.filter(processing_status=MediaProcessingStatus.FAILED)
        search = request.query_params.get("search", "").strip()
        if search:
            assets = assets.filter(original_filename__icontains=search)

        paginator = Paginator(assets.select_related("event", "studio"), 50)
        page = paginator.get_page(request.query_params.get("page"))
        results = MediaAssetSerializer(
            page.object_list,
            many=True,
            context={"request": request},
        ).data
        upload_failures = []
        upload_failure_pages = 1
        if media_filter == "failed":
            failed_uploads = UploadBatchFile.objects.filter(
                batch__event=event,
                status=UploadBatchFileStatus.FAILED,
            ).select_related("batch").order_by("-batch__created_at", "id")
            if search:
                failed_uploads = failed_uploads.filter(
                    original_filename__icontains=search
                )
            failed_paginator = Paginator(failed_uploads, 50)
            failed_page = failed_paginator.get_page(
                request.query_params.get("page")
            )
            upload_failure_pages = failed_paginator.num_pages
            upload_failures = UploadBatchFileSerializer(
                failed_page.object_list,
                many=True,
            ).data
        return Response(
            {
                "count": paginator.count,
                "page": page.number,
                "pages": max(paginator.num_pages, upload_failure_pages),
                "results": results,
                "upload_failures": upload_failures,
                "overview": {
                    key: value or 0 for key, value in overview.items()
                },
            }
        )

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, EVENT_EDIT_ROLES)
        if event.status == EventStatus.ARCHIVED:
            return Response(
                {"detail": "Restore the event before uploading media."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        uploaded_file = request.FILES.get("file")
        if uploaded_file is None:
            return Response(
                {"file": "A media file is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        batch = UploadBatch.objects.create(
            studio=event.studio,
            event=event,
            uploaded_by=request.user,
            total_files=1,
            status=UploadBatchStatus.UPLOADING,
        )
        try:
            original_filename = _safe_original_filename(uploaded_file.name)
        except MediaUploadError as exc:
            _finish_batch(batch)
            return Response({"file": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        batch_file = UploadBatchFile.objects.create(
            batch=batch,
            client_file_id=uuid.uuid4(),
            original_filename=original_filename,
        )
        success, result, result_status = _receive_upload(batch_file, uploaded_file)
        if not success:
            _finish_batch(batch)
            return Response(
                {"detail": result, "batch": UploadBatchSerializer(batch).data},
                status=result_status,
            )
        _finish_batch(batch)
        ai_processing = _enqueue_face_processing(result, batch, request.user)
        return Response(
            {
                "media": MediaAssetSerializer(
                    result,
                    context={"request": request},
                ).data,
                "batch": UploadBatchSerializer(batch).data,
                "ai_processing": ai_processing,
            },
            status=result_status,
        )


class EventMediaBatchCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, EVENT_EDIT_ROLES)
        if event.status == EventStatus.ARCHIVED:
            return Response(
                {"detail": "Restore the event before uploading media."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        files = request.data.get("files")
        max_files = settings.MEDIA_MAX_FILES_PER_BATCH
        if not isinstance(files, list) or not files:
            return Response(
                {"files": "Provide at least one file for the upload batch."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(files) > max_files:
            return Response(
                {"files": f"A batch may contain at most {max_files} files."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        normalized_files = []
        seen_ids = set()
        try:
            for entry in files:
                client_file_id = uuid.UUID(str(entry["client_file_id"]))
                if client_file_id in seen_ids:
                    raise ValueError("Duplicate client_file_id.")
                seen_ids.add(client_file_id)
                normalized_files.append(
                    {
                        "client_file_id": client_file_id,
                        "original_filename": _safe_original_filename(
                            entry.get("original_filename")
                        ),
                    }
                )
        except (KeyError, TypeError, ValueError, MediaUploadError):
            return Response(
                {"files": "Each file requires a unique id and valid filename."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            batch = UploadBatch.objects.create(
                studio=event.studio,
                event=event,
                uploaded_by=request.user,
                total_files=len(normalized_files),
                status=UploadBatchStatus.UPLOADING,
            )
            UploadBatchFile.objects.bulk_create(
                [
                    UploadBatchFile(
                        batch=batch,
                        client_file_id=entry["client_file_id"],
                        original_filename=entry["original_filename"],
                    )
                    for entry in normalized_files
                ]
            )
        return Response(
            UploadBatchSerializer(batch).data,
            status=status.HTTP_201_CREATED,
        )


class UploadBatchFileView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, batch_id, file_id):
        batch = _batch_for_request(request, batch_id)
        try:
            batch_file = batch.files.get(client_file_id=file_id)
        except UploadBatchFile.DoesNotExist as exc:
            raise Http404 from exc
        if batch.event.status == EventStatus.ARCHIVED:
            return Response(
                {"detail": "Restore the event before uploading media."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        uploaded_file = request.FILES.get("file")
        if uploaded_file is None:
            return Response(
                {"file": "A media file is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        success, result, result_status = _receive_upload(batch_file, uploaded_file)
        if not success:
            return Response(
                {
                    "detail": result,
                    "file": {
                        "client_file_id": str(batch_file.client_file_id),
                        "status": batch_file.status,
                        "error_message": batch_file.error_message,
                    },
                },
                status=result_status,
            )
        ai_processing = _enqueue_face_processing(result, batch, request.user)
        return Response(
            {
                "media": MediaAssetSerializer(
                    result,
                    context={"request": request},
                ).data,
                "ai_processing": ai_processing,
            },
            status=result_status,
        )


class UploadBatchDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, batch_id):
        batch = _batch_for_request(request, batch_id)
        _refresh_batch_counts(batch)
        return Response(UploadBatchSerializer(batch).data)


class UploadBatchCompleteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, batch_id):
        batch = _batch_for_request(request, batch_id)
        if batch.status not in (
            UploadBatchStatus.COMPLETED,
            UploadBatchStatus.PARTIALLY_FAILED,
            UploadBatchStatus.FAILED,
        ):
            _finish_batch(batch)
        return Response(UploadBatchSerializer(batch).data)


class EventMediaDetailView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def _get_asset(self, request, event_id, media_id, roles=None):
        event = _event_for_request(request, event_id, roles)
        try:
            return Photo.objects.get(
                event=event,
                pk=media_id,
                is_deleted=False,
            )
        except Photo.DoesNotExist as exc:
            raise Http404 from exc

    def get(self, request, event_id, media_id):
        asset = self._get_asset(request, event_id, media_id)
        return Response(
            MediaAssetSerializer(asset, context={"request": request}).data
        )

    def patch(self, request, event_id, media_id):
        asset = self._get_asset(request, event_id, media_id, EVENT_MANAGEMENT_ROLES)
        if set(request.data) != {"is_published"} or not isinstance(
            request.data.get("is_published"), bool
        ):
            return Response(
                {"is_published": "Provide a boolean publication value."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        asset.is_published = request.data["is_published"]
        asset.save(update_fields=["is_published", "updated_at"])
        return Response(
            MediaAssetSerializer(asset, context={"request": request}).data
        )

    def delete(self, request, event_id, media_id):
        asset = self._get_asset(request, event_id, media_id, EVENT_MANAGEMENT_ROLES)
        asset.is_deleted = True
        asset.save(update_fields=["is_deleted", "updated_at"])
        from ai_processing.services import archive_photo_face_data

        archive_photo_face_data(asset.event, [asset.pk])
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventMediaRestoreView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, event_id, media_id):
        event = _event_for_request(request, event_id, EVENT_MANAGEMENT_ROLES)
        try:
            asset = Photo.objects.get(
                event=event,
                pk=media_id,
                is_deleted=True,
            )
        except Photo.DoesNotExist as exc:
            raise Http404 from exc
        asset.is_deleted = False
        asset.save(update_fields=["is_deleted", "updated_at"])
        return Response(
            MediaAssetSerializer(asset, context={"request": request}).data
        )


class EventMediaBulkActionView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, EVENT_MANAGEMENT_ROLES)
        action = request.data.get("action")
        media_ids = request.data.get("media_ids")
        actions = {
            "publish": {"is_published": True, "is_deleted": False},
            "unpublish": {"is_published": False, "is_deleted": False},
            "archive": {"is_deleted": True},
            "restore": {"is_deleted": False},
        }
        if action not in actions or not isinstance(media_ids, list) or not media_ids:
            return Response(
                {"detail": "Provide a supported action and one or more media_ids."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            normalized_ids = [str(uuid.UUID(str(media_id))) for media_id in media_ids]
        except (TypeError, ValueError, AttributeError):
            return Response(
                {"media_ids": "Every media id must be a valid UUID."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(normalized_ids) != len(set(normalized_ids)):
            return Response(
                {"media_ids": "Duplicate media ids are not allowed."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        assets = Photo.objects.filter(event=event, pk__in=normalized_ids)
        if assets.count() != len(normalized_ids):
            raise Http404
        assets.update(**actions[action], updated_at=timezone.now())
        updated_count = assets.count()
        if action == "archive":
            from ai_processing.services import archive_photo_face_data

            archive_photo_face_data(event, normalized_ids)
        return Response({"updated": updated_count, "action": action})


class EventMediaFileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id, media_id, kind):
        event = _event_for_request(request, event_id)
        try:
            asset = Photo.objects.get(
                event=event,
                pk=media_id,
                is_deleted=False,
            )
        except Photo.DoesNotExist as exc:
            raise Http404 from exc
        if kind == "thumbnail":
            file_field = asset.thumbnail_file
            content_type = "image/jpeg"
        elif kind == "file":
            file_field = asset.image_file
            content_type = asset.mime_type or "application/octet-stream"
        else:
            raise Http404
        if not file_field or not file_field.storage.exists(file_field.name):
            raise Http404
        try:
            media_file = file_field.open("rb")
        except OSError as exc:
            raise Http404 from exc
        response = FileResponse(
            media_file,
            as_attachment=request.query_params.get("download") == "true",
            filename=(
                asset.original_filename
                if kind == "file"
                else f"{asset.pk}-thumbnail.jpg"
            ),
            content_type=content_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


def _public_gallery_event(request, public_token):
    try:
        event = Event.objects.select_related("studio", "settings").get(
            public_token=public_token
        )
    except Event.DoesNotExist as exc:
        raise Http404 from exc
    settings_obj = event.settings
    if not settings_obj.is_gallery_available():
        raise Http404
    access, raw_token = gallery_access_from_request(request, event)
    request._public_gallery_access = access
    request._public_gallery_token = raw_token
    return event


def _public_people_enabled(event):
    if not (
        event.settings.allow_ai_people
        and event.settings.face_processing_enabled
        and EventFaceConsent.objects.filter(
            event=event,
            revoked_at__isnull=True,
        ).exists()
    ):
        raise Http404


def _public_person_group(event, group_token):
    _public_people_enabled(event)
    try:
        return PersonGroup.objects.get(
            event=event,
            public_token=group_token,
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
            is_confirmed=True,
            is_hidden=False,
        )
    except PersonGroup.DoesNotExist as exc:
        raise Http404 from exc


def _visible_group_photos(event, groups):
    return Photo.objects.filter(
        event=event,
        media_type=MediaType.IMAGE,
        is_deleted=False,
        is_published=True,
        detected_faces__event=event,
        detected_faces__pipeline_version=settings.AI_FACE_MODEL_VERSION,
        detected_faces__group_assignments__event=event,
        detected_faces__group_assignments__group__in=groups,
    ).distinct()


def _public_people_groups(event):
    photo_filter = Q(
        face_assignments__event=event,
        face_assignments__face__event=event,
        face_assignments__face__pipeline_version=settings.AI_FACE_MODEL_VERSION,
        face_assignments__face__photo__event=event,
        face_assignments__face__photo__media_type=MediaType.IMAGE,
        face_assignments__face__photo__is_deleted=False,
        face_assignments__face__photo__is_published=True,
    )
    assignments = PersonGroupFace.objects.filter(
        event=event,
        face__event=event,
        face__pipeline_version=settings.AI_FACE_MODEL_VERSION,
        face__photo__event=event,
        face__photo__media_type=MediaType.IMAGE,
        face__photo__is_deleted=False,
        face__photo__is_published=True,
    ).select_related("face__photo").order_by("-face__confidence", "face_id")
    groups = list(
        PersonGroup.objects.filter(
            event=event,
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
            is_confirmed=True,
            is_hidden=False,
        )
        .annotate(
            photo_count=Count(
                "face_assignments__face__photo_id",
                distinct=True,
                filter=photo_filter,
            )
        )
        .filter(photo_count__gt=0)
        .order_by("created_at", "pk")
        .prefetch_related(
            Prefetch("face_assignments", queryset=assignments)
        )
    )

    clusters = []
    threshold = settings.AI_FACE_CLUSTER_SIMILARITY_THRESHOLD
    margin = settings.AI_FACE_CLUSTER_AMBIGUITY_MARGIN
    for group in groups:
        visible_assignments = list(group.face_assignments.all())
        if not visible_assignments:
            continue
        cover_assignment = next(
            (
                assignment
                for assignment in visible_assignments
                if assignment.face_id == group.cover_face_id
            ),
            visible_assignments[0],
        )
        vector = np.asarray(
            decrypt_embedding(cover_assignment.face.encrypted_embedding),
            dtype=np.float32,
        )
        norm = float(np.linalg.norm(vector))
        normalized_vector = vector / norm if np.isfinite(norm) and norm else None
        item = {
            "group": group,
            "photo_ids": {
                assignment.face.photo_id for assignment in visible_assignments
            },
            "vector": normalized_vector,
        }

        scores = []
        if normalized_vector is not None:
            for index, cluster in enumerate(clusters):
                cluster_vectors = [
                    member["vector"]
                    for member in cluster["members"]
                    if member["vector"] is not None
                ]
                if cluster_vectors:
                    similarity = min(
                        float(np.dot(member_vector, normalized_vector))
                        for member_vector in cluster_vectors
                    )
                    scores.append((similarity, index))
        scores.sort(reverse=True)

        if scores and scores[0][0] >= threshold and not (
            len(scores) > 1 and scores[0][0] - scores[1][0] < margin
        ):
            clusters[scores[0][1]]["members"].append(item)
        else:
            clusters.append({"members": [item]})

    return clusters


def _public_groups_for_person(event, group):
    for cluster in _public_people_groups(event):
        groups = [member["group"] for member in cluster["members"]]
        if any(member.pk == group.pk for member in groups):
            return groups
    return [group]


def _public_media_context(request, public_token):
    return {
        "request": request,
        "public_token": public_token,
        "guest_access_token": request._public_gallery_token,
    }


def _public_file_response(request, media_file, content_type, filename, download):
    range_header = request.headers.get("Range")
    if not range_header:
        response = FileResponse(
            media_file,
            as_attachment=download,
            filename=filename,
            content_type=content_type,
        )
        response["Accept-Ranges"] = "bytes"
    else:
        total_size = media_file.size
        if not range_header.startswith("bytes=") or "," in range_header:
            media_file.close()
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{total_size}"
            return response
        start_text, separator, end_text = range_header[6:].partition("-")
        if not separator:
            media_file.close()
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{total_size}"
            return response
        try:
            if not start_text:
                suffix_size = int(end_text)
                start = max(total_size - suffix_size, 0)
                end = total_size - 1
            else:
                start = int(start_text)
                end = min(int(end_text), total_size - 1) if end_text else total_size - 1
        except ValueError:
            start, end = -1, -1
        if start < 0 or end < start or start >= total_size:
            media_file.close()
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{total_size}"
            return response
        remaining = end - start + 1
        media_file.seek(start)

        def ranged_content():
            nonlocal remaining
            try:
                while remaining:
                    chunk = media_file.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
            finally:
                media_file.close()

        response = StreamingHttpResponse(
            ranged_content(),
            status=206,
            content_type=content_type,
        )
        response["Accept-Ranges"] = "bytes"
        response["Content-Range"] = f"bytes {start}-{end}/{total_size}"
        response["Content-Length"] = str(end - start + 1)
        response["Content-Disposition"] = content_disposition_header(
            download,
            filename,
        )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


class PublicGalleryMediaListView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_gallery"

    def get(self, request, public_token):
        event = _public_gallery_event(request, public_token)
        media_type = request.query_params.get("type", MediaType.IMAGE)
        if media_type not in (MediaType.IMAGE, MediaType.VIDEO):
            raise ValidationError({"type": "Use image or video."})
        if media_type == MediaType.VIDEO and not event.settings.allow_video_view:
            raise Http404
        assets = Photo.objects.filter(
            event=event,
            is_deleted=False,
            is_published=True,
            media_type=media_type,
        )
        page = Paginator(assets.order_by("-uploaded_at"), 50).get_page(
            request.query_params.get("page")
        )
        return Response(
            {
                "count": assets.count(),
                "page": page.number,
                "pages": page.paginator.num_pages,
                "allow_download": event.settings.allow_download,
                "results": PublicGalleryMediaSerializer(
                    page.object_list,
                    many=True,
                    context=_public_media_context(request, public_token),
                ).data,
            }
        )


class PublicGalleryMediaFileView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_gallery"

    def get(self, request, public_token, media_id, kind):
        event = _public_gallery_event(request, public_token)
        try:
            asset = Photo.objects.get(
                pk=media_id,
                event=event,
                is_deleted=False,
                is_published=True,
            )
        except Photo.DoesNotExist as exc:
            raise Http404 from exc
        if asset.media_type == MediaType.VIDEO and not event.settings.allow_video_view:
            raise Http404
        download = request.query_params.get("download") == "true"
        if download and not event.settings.allow_download:
            raise PermissionDenied("Downloads are disabled for this gallery.")
        if kind == "thumbnail":
            file_field = asset.thumbnail_file
            content_type = "image/jpeg"
        elif kind == "file":
            file_field = asset.image_file
            content_type = asset.mime_type or "application/octet-stream"
        else:
            raise Http404
        if not file_field or not file_field.storage.exists(file_field.name):
            raise Http404
        try:
            media_file = file_field.open("rb")
        except OSError as exc:
            raise Http404 from exc
        response = _public_file_response(
            request,
            media_file,
            content_type,
            asset.original_filename,
            download,
        )
        if download and kind == "file" and response.status_code in (200, 206):
            DownloadLog.objects.create(
                event=event,
                studio_id=event.studio_id,
                photo=asset,
                guest_session_token=request._public_gallery_access["session_id"],
                ip_address=request.META.get("REMOTE_ADDR"),
            )
        return response


class PublicGalleryPeopleListView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_gallery"

    def get(self, request, public_token):
        event = _public_gallery_event(request, public_token)
        _public_people_enabled(event)
        groups = _public_people_groups(event)
        group_numbers = {
            cluster["members"][0]["group"].pk: index + 1
            for index, cluster in enumerate(groups)
        }
        page = Paginator(groups, 24).get_page(request.query_params.get("page"))
        results = []
        for cluster in page.object_list:
            members = cluster["members"]
            primary = members[0]
            group = primary["group"]
            display_name = next(
                (
                    member["group"].display_name
                    for member in members
                    if member["group"].display_name
                ),
                "",
            )
            cover_path = reverse(
                "galleries:public-gallery-person-cover",
                args=[public_token, group.public_token],
            )
            cover_path = (
                f"{cover_path}?{urlencode({'access': request._public_gallery_token})}"
            )
            results.append(
                {
                    "key": group.public_token,
                    "name": display_name or f"Person {group_numbers[group.pk]}",
                    "photo_count": len(
                        set().union(*(member["photo_ids"] for member in members))
                    ),
                    "cover_url": request.build_absolute_uri(cover_path),
                }
            )
        return Response(
            {
                "count": len(groups),
                "page": page.number,
                "pages": page.paginator.num_pages,
                "results": PublicPersonGroupSerializer(results, many=True).data,
            }
        )


class PublicGalleryPersonCoverView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_gallery"

    def get(self, request, public_token, group_token):
        event = _public_gallery_event(request, public_token)
        group = _public_person_group(event, group_token)
        assignments = group.face_assignments.filter(
            event=event,
            face__event=event,
            face__pipeline_version=group.pipeline_version,
            face__photo__event=event,
            face__photo__media_type=MediaType.IMAGE,
            face__photo__is_deleted=False,
            face__photo__is_published=True,
        ).select_related("face__photo").order_by(
            "face__photo__uploaded_at",
            "face__ordinal",
        )
        assignment = assignments.filter(face_id=group.cover_face_id).first()
        if assignment is None:
            assignment = assignments.first()
        if assignment is None:
            raise Http404
        try:
            preview = render_face_preview(assignment.face)
        except FacePreviewError as exc:
            logger.exception(
                "Could not create public face preview for group %s",
                group.pk,
            )
            raise Http404 from exc
        response = HttpResponse(preview, content_type="image/jpeg")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = 'inline; filename="person-cover.jpg"'
        return response


class PublicGalleryPersonPhotosView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_gallery"

    def get(self, request, public_token, group_token):
        event = _public_gallery_event(request, public_token)
        group = _public_person_group(event, group_token)
        groups = _public_groups_for_person(event, group)
        photos = _visible_group_photos(event, groups).order_by("-uploaded_at")
        page = Paginator(photos, 50).get_page(request.query_params.get("page"))
        return Response(
            {
                "count": photos.count(),
                "page": page.number,
                "pages": page.paginator.num_pages,
                "allow_download": event.settings.allow_download,
                "results": PublicGalleryMediaSerializer(
                    page.object_list,
                    many=True,
                    context=_public_media_context(request, public_token),
                ).data,
            }
        )
