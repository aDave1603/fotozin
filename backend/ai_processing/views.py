"""Authenticated event-scoped face-processing and people-group APIs."""

import logging
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from events.models import Event, EventSettings
from events.permissions import (
    EVENT_MANAGEMENT_ROLES,
    accessible_events,
    has_event_role,
)
from galleries.models import AIProcessingStatus, Photo
from galleries.serializers import MediaAssetSerializer

from ai_processing.models import (
    DetectedFace,
    EventFaceConsent,
    FaceJobPhotoStatus,
    FaceJobStatus,
    FaceProcessingJob,
    FaceProcessingJobPhoto,
    PersonGroup,
    PersonGroupAuditLog,
    PersonGroupFace,
)
from ai_processing.face_previews import FacePreviewError, render_face_preview
from ai_processing.serializers import (
    DetectedFaceSerializer,
    EventFaceConsentSerializer,
    FaceProcessingJobSerializer,
    PersonGroupSerializer,
    PersonGroupSummarySerializer,
)
from ai_processing.services import (
    AIConfigurationError,
    FaceProcessingError,
    assert_ai_configuration,
    event_processing_enabled,
    has_active_consent,
    job_overview,
    queue_event_photos,
    record_group_change,
    request_job_cancellation,
    retry_failed_job,
)


logger = logging.getLogger(__name__)


def _event_for_request(request, event_id, manage=False):
    try:
        event = accessible_events(request.user).get(pk=event_id)
    except Event.DoesNotExist as exc:
        raise Http404 from exc
    if manage and not has_event_role(
        request.user,
        event,
        EVENT_MANAGEMENT_ROLES,
    ):
        raise PermissionDenied("You cannot manage face processing for this event.")
    return event


def _job_for_request(request, job_id, manage=False):
    try:
        job = FaceProcessingJob.objects.select_related("event").get(pk=job_id)
    except FaceProcessingJob.DoesNotExist as exc:
        raise Http404 from exc
    event = _event_for_request(request, job.event_id, manage=manage)
    if job.studio_id != event.studio_id:
        raise Http404
    return job


def _serialize_consent(event):
    consent = EventFaceConsent.objects.filter(event=event).first()
    if not consent:
        return {
            "is_active": False,
            "confirmed_at": None,
            "notice_version": None,
            "revoked_at": None,
        }
    return EventFaceConsentSerializer(consent).data


def _require_active_consent(event):
    if not (
        has_active_consent(event.pk)
        and EventSettings.objects.filter(
            event=event,
            face_processing_enabled=True,
        ).exists()
    ):
        raise Http404


class PeoplePagination(PageNumberPagination):
    page_size = 24
    page_size_query_param = "page_size"
    max_page_size = 100


class NoFacePhotoPagination(PageNumberPagination):
    page_size = 24
    page_query_param = "photo_page"
    page_size_query_param = "photo_page_size"
    max_page_size = 48


def _event_people_groups(event):
    return (
        event.person_groups.filter(
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
        )
        .annotate(
            annotated_face_count=Count("face_assignments"),
            photo_count=Count(
                "face_assignments__face__photo_id",
                distinct=True,
            ),
        )
    )


def _annotate_group(group):
    return _event_people_groups(group.event).get(pk=group.pk)


def _group_for_event(event, group_id):
    try:
        return PersonGroup.objects.get(
            pk=group_id,
            event=event,
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
        )
    except PersonGroup.DoesNotExist as exc:
        raise Http404 from exc


def _group_numbers(event):
    group_ids = list(
        event.person_groups.filter(
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
        ).order_by("created_at", "pk").values_list("pk", flat=True)
    )
    return {group_id: index + 1 for index, group_id in enumerate(group_ids)}


def _group_names(event):
    numbers = _group_numbers(event)
    groups = event.person_groups.filter(
        pipeline_version=settings.AI_FACE_MODEL_VERSION,
    ).values("id", "display_name")
    return {
        group["id"]: group["display_name"] or f"Person {numbers[group['id']]}"
        for group in groups
    }


def _people_stats(event):
    groups = event.person_groups.filter(
        pipeline_version=settings.AI_FACE_MODEL_VERSION,
    )
    faces = DetectedFace.objects.filter(
        event=event,
        pipeline_version=settings.AI_FACE_MODEL_VERSION,
        photo__is_deleted=False,
    )
    return {
        "detected_faces": faces.count(),
        "people": groups.filter(face_assignments__isnull=False).distinct().count(),
        "unassigned_faces": faces.filter(
            group_assignments__isnull=True
        ).count(),
        "needs_review": groups.filter(
            is_confirmed=False,
            is_hidden=False,
        ).count(),
        "hidden_groups": groups.filter(is_hidden=True).count(),
        "processing_status": (
            event.face_processing_jobs.order_by("-created_at")
            .values_list("status", flat=True)
            .first()
        ),
    }


class EventFaceProcessingView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id):
        event = _event_for_request(request, event_id)
        settings_obj, _ = EventSettings.objects.get_or_create(event=event)
        jobs = event.face_processing_jobs.prefetch_related("photo_items__photo")[:10]
        groups = []
        if event_processing_enabled(event.pk):
            groups = event.person_groups.filter(
                pipeline_version=settings.AI_FACE_MODEL_VERSION
            ).prefetch_related("face_assignments__face__photo")
        return Response(
            {
                "event_id": str(event.pk),
                "face_processing_enabled": settings_obj.face_processing_enabled,
                "allow_ai_people": settings_obj.allow_ai_people,
                "consent": _serialize_consent(event),
                "pipeline_version": settings.AI_FACE_MODEL_VERSION,
                "retention_days": settings.AI_FACE_RETENTION_DAYS,
                "overview": job_overview(event),
                "jobs": FaceProcessingJobSerializer(
                    jobs,
                    many=True,
                    context={"request": request},
                ).data,
                "groups": PersonGroupSerializer(
                    groups,
                    many=True,
                    context={"request": request},
                ).data,
            }
        )

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, manage=True)
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Provide a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        retry_no_faces = request.data.get("retry_no_faces", False)
        if not isinstance(retry_no_faces, bool):
            return Response(
                {"retry_no_faces": ["Must be a boolean."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not event_processing_enabled(event.pk):
            return Response(
                {
                    "detail": (
                        "Enable face processing and confirm the event "
                        "attestation first."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        try:
            assert_ai_configuration()
        except AIConfigurationError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        try:
            job, queued = queue_event_photos(
                event,
                created_by=request.user,
                retry_no_faces=retry_no_faces,
            )
        except FaceProcessingError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            {
                "queued_photos": queued,
                "job": FaceProcessingJobSerializer(job).data if job else None,
            },
            status=status.HTTP_202_ACCEPTED if job else status.HTTP_200_OK,
        )


class EventFaceConsentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, manage=True)
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Provide an acknowledgment object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if request.data.get("acknowledged") is not True:
            return Response(
                {
                    "acknowledged": (
                        "Confirm that required notice and authorization have been "
                        "obtained for face processing in this event."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            assert_ai_configuration()
        except AIConfigurationError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        try:
            with transaction.atomic():
                consent, _ = EventFaceConsent.objects.get_or_create(
                    event=event,
                    defaults={
                        "confirmed_by": request.user,
                        "notice_version": settings.AI_FACE_PROCESSING_NOTICE_VERSION,
                    },
                )
                consent.confirmed_by = request.user
                consent.confirmed_at = timezone.now()
                consent.notice_version = settings.AI_FACE_PROCESSING_NOTICE_VERSION
                consent.revoked_by = None
                consent.revoked_at = None
                consent.save(
                    update_fields=[
                        "confirmed_by",
                        "confirmed_at",
                        "notice_version",
                        "revoked_by",
                        "revoked_at",
                        "updated_at",
                    ]
                )
                event_settings, _ = EventSettings.objects.get_or_create(event=event)
                event_settings.face_processing_enabled = True
                event_settings.save(
                    update_fields=["face_processing_enabled", "updated_at"]
                )
                job, queued = queue_event_photos(event, created_by=request.user)
        except FaceProcessingError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            {
                "consent": _serialize_consent(event),
                "face_processing_enabled": True,
                "queued_photos": queued,
                "job_id": str(job.pk) if job else None,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, event_id):
        event = _event_for_request(request, event_id, manage=True)
        now = timezone.now()
        with transaction.atomic():
            consent = EventFaceConsent.objects.filter(event=event).first()
            if consent and consent.revoked_at is None:
                consent.revoked_by = request.user
                consent.revoked_at = now
                consent.save(
                    update_fields=["revoked_by", "revoked_at", "updated_at"]
                )
            event_settings, _ = EventSettings.objects.get_or_create(event=event)
            event_settings.face_processing_enabled = False
            event_settings.save(
                update_fields=["face_processing_enabled", "updated_at"]
            )
            FaceProcessingJob.objects.filter(
                event=event,
                status__in=[FaceJobStatus.QUEUED, FaceJobStatus.PROCESSING],
            ).update(
                status=FaceJobStatus.CANCELLED,
                cancel_requested=True,
                completed_at=now,
                error_message="Face processing consent was withdrawn.",
            )
            FaceProcessingJobPhoto.objects.filter(job__event=event).update(
                status=FaceJobPhotoStatus.CANCELLED,
                error_message="Face processing consent was withdrawn.",
                completed_at=now,
            )
            PersonGroupFace.objects.filter(event=event).delete()
            PersonGroup.objects.filter(event=event).delete()
            DetectedFace.objects.filter(event=event).delete()
            Photo.objects.filter(event=event).update(
                ai_status=AIProcessingStatus.DISABLED,
                faces_detected_count=0,
            )
            PersonGroupAuditLog.objects.create(
                studio=event.studio,
                event=event,
                actor=request.user,
                action="consent_revoked",
                summary="Face features and people groups removed after withdrawal.",
            )
        return Response(
            {
                "face_processing_enabled": False,
                "consent": _serialize_consent(event),
                "biometric_data_removed": True,
            }
        )


class FaceProcessingJobActionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, job_id, action):
        job = _job_for_request(request, job_id, manage=True)
        if action == "cancel":
            try:
                request_job_cancellation(job)
            except FaceProcessingError as exc:
                return Response(
                    {"detail": str(exc)},
                    status=status.HTTP_409_CONFLICT,
                )
            job.refresh_from_db()
            return Response(FaceProcessingJobSerializer(job).data)
        if action == "retry":
            if not event_processing_enabled(job.event_id):
                return Response(
                    {
                        "detail": (
                            "Face processing is disabled or consent is not active."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            try:
                assert_ai_configuration()
            except AIConfigurationError as exc:
                return Response(
                    {"detail": str(exc)},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            new_job, queued = retry_failed_job(job)
            if not new_job:
                return Response(
                    {"detail": "This job has no retryable failed images."},
                    status=status.HTTP_409_CONFLICT,
                )
            return Response(
                {
                    "queued_photos": queued,
                    "job": FaceProcessingJobSerializer(new_job).data,
                },
                status=status.HTTP_202_ACCEPTED,
            )
        raise Http404


class EventPeopleListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id):
        event = _event_for_request(request, event_id)
        if not event_processing_enabled(event.pk):
            return Response({
                "count": 0,
                "next": None,
                "previous": None,
                "results": [],
                "stats": {
                    "detected_faces": 0,
                    "people": 0,
                    "unassigned_faces": 0,
                    "needs_review": 0,
                    "hidden_groups": 0,
                    "processing_status": None,
                },
            })
        groups = _event_people_groups(event)
        group_numbers = _group_numbers(event)
        search = request.query_params.get("search", "").strip()
        if search:
            if len(search) > 120:
                return Response(
                    {"search": "Use a search term of at most 120 characters."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            matching_defaults = [
                group_id
                for group_id, number in group_numbers.items()
                if search.casefold() in f"person {number}".casefold()
            ]
            groups = groups.filter(
                Q(display_name__icontains=search)
                | Q(pk__in=matching_defaults)
            )
        group_filter = request.query_params.get("status", "")
        if group_filter == "confirmed":
            groups = groups.filter(is_confirmed=True, is_hidden=False)
        elif group_filter == "review":
            groups = groups.filter(is_confirmed=False, is_hidden=False)
        elif group_filter == "hidden":
            groups = groups.filter(is_hidden=True)
        elif group_filter:
            return Response(
                {"status": "Use confirmed, review, or hidden."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ordering = {
            "name": ("display_name", "created_at", "pk"),
            "photo_count": ("-photo_count", "display_name", "pk"),
            "created": ("-created_at", "pk"),
            "updated": ("-updated_at", "pk"),
        }.get(request.query_params.get("ordering", "updated"))
        if ordering is None:
            return Response(
                {"ordering": "Use name, photo_count, created, or updated."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        groups = groups.order_by(*ordering)
        paginator = PeoplePagination()
        page = paginator.paginate_queryset(groups, request, view=self)
        stats = _people_stats(event)
        return Response(
            {
                **paginator.get_paginated_response(
                    PersonGroupSummarySerializer(
                        page,
                        many=True,
                        context={
                            "request": request,
                            "group_numbers": group_numbers,
                        },
                    ).data
                ).data,
                "stats": stats,
            }
        )


class PersonGroupDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id, group_id):
        event = _event_for_request(request, event_id)
        _require_active_consent(event)
        group = _group_for_event(event, group_id)
        group_numbers = _group_numbers(event)
        return Response(
            PersonGroupSummarySerializer(
                _annotate_group(group),
                context={
                    "request": request,
                    "group_numbers": group_numbers,
                },
            ).data
        )

    def patch(self, request, event_id, group_id):
        event = _event_for_request(request, event_id, manage=True)
        _require_active_consent(event)
        group = _group_for_event(event, group_id)
        allowed = {"display_name", "is_hidden", "is_confirmed", "cover_face_id"}
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Provide an object with group fields to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not request.data:
            return Response(
                {"detail": "Provide at least one group field to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if set(request.data) - allowed:
            return Response(
                {"detail": "Only display_name, is_hidden, is_confirmed, and cover_face_id may be changed."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        manual_review = any(
            key in request.data for key in ("display_name", "cover_face_id")
        )
        if "display_name" in request.data:
            name = request.data["display_name"]
            if not isinstance(name, str) or len(name.strip()) > 120:
                return Response(
                    {"display_name": "Use a name of at most 120 characters."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            group.display_name = name.strip()
        if "is_hidden" in request.data:
            if not isinstance(request.data["is_hidden"], bool):
                return Response(
                    {"is_hidden": "Provide a true or false value."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            group.is_hidden = request.data["is_hidden"]
        if "is_confirmed" in request.data:
            if not isinstance(request.data["is_confirmed"], bool):
                return Response(
                    {"is_confirmed": "Provide a true or false value."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            group.is_confirmed = request.data["is_confirmed"]
        elif manual_review:
            group.is_confirmed = True
        if "cover_face_id" in request.data:
            face_id = request.data["cover_face_id"]
            if face_id is None:
                group.cover_face = None
            else:
                try:
                    face_id = uuid.UUID(str(face_id))
                except (TypeError, ValueError, AttributeError):
                    return Response(
                        {"cover_face_id": "Provide a valid face id or null."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                try:
                    assignment = PersonGroupFace.objects.select_related("face").get(
                        group=group,
                        face_id=face_id,
                        event=event,
                    )
                except PersonGroupFace.DoesNotExist as exc:
                    raise Http404 from exc
                group.cover_face = assignment.face
        group.save()
        record_group_change(
            event,
            request.user,
            "group_updated",
            "A person group was renamed, reviewed, hidden, restored, or had its cover changed.",
        )
        return Response(
            PersonGroupSummarySerializer(
                _annotate_group(group),
                context={
                    "request": request,
                    "group_numbers": _group_numbers(event),
                },
            ).data
        )


class PersonGroupPhotosView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id, group_id):
        event = _event_for_request(request, event_id)
        _require_active_consent(event)
        group = _group_for_event(event, group_id)
        photos = Photo.objects.filter(
            event=event,
            is_deleted=False,
            detected_faces__group_assignments__group=group,
        ).distinct().order_by("-uploaded_at", "pk")
        paginator = PeoplePagination()
        page = paginator.paginate_queryset(photos, request, view=self)
        photo_ids = [photo.pk for photo in page]
        faces_by_photo = {}
        faces = (
            DetectedFace.objects.filter(
                event=event,
                photo_id__in=photo_ids,
                photo__is_deleted=False,
            )
            .select_related("photo")
            .prefetch_related("group_assignments__group")
            .order_by("photo_id", "ordinal")
        )
        group_names = _group_names(event)
        for face in faces:
            assignment = next(iter(face.group_assignments.all()), None)
            faces_by_photo.setdefault(face.photo_id, []).append(
                {
                    "id": str(face.pk),
                    "bbox": face.bbox,
                    "confidence": face.confidence,
                    "thumbnail_url": request.build_absolute_uri(
                        f"/api/events/{event.pk}/face-previews/{face.pk}/"
                    ),
                    "group_id": str(assignment.group_id) if assignment else None,
                    "group_name": (
                        group_names.get(assignment.group_id)
                        if assignment else None
                    ),
                }
            )
        results = [
            {
                "id": str(photo.pk),
                "original_filename": photo.original_filename,
                "uploaded_at": photo.uploaded_at,
                "width": photo.width,
                "height": photo.height,
                "image_url": request.build_absolute_uri(
                    f"/api/events/{event.pk}/media/{photo.pk}/file/"
                ),
                "thumbnail_url": request.build_absolute_uri(
                    f"/api/events/{event.pk}/media/{photo.pk}/thumbnail/"
                ),
                "faces": faces_by_photo.get(photo.pk, []),
            }
            for photo in page
        ]
        return Response(
            {
                **paginator.get_paginated_response(results).data,
            }
        )


class EventUnassignedFacesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id):
        event = _event_for_request(request, event_id)
        _require_active_consent(event)
        faces = DetectedFace.objects.filter(
            event=event,
            pipeline_version=settings.AI_FACE_MODEL_VERSION,
            photo__is_deleted=False,
            group_assignments__isnull=True,
        ).select_related("photo").order_by("-confidence", "created_at", "pk")
        paginator = PeoplePagination()
        page = paginator.paginate_queryset(faces, request, view=self)
        no_face_photos = Photo.objects.filter(
            event=event,
            is_deleted=False,
            ai_status=AIProcessingStatus.COMPLETED,
            faces_detected_count=0,
            face_processing_records__pipeline_version=settings.AI_FACE_MODEL_VERSION,
            face_processing_records__status=FaceJobPhotoStatus.COMPLETED,
            face_processing_records__detected_face_count=0,
        ).distinct().order_by("-uploaded_at", "pk")
        no_face_paginator = NoFacePhotoPagination()
        no_face_page = no_face_paginator.paginate_queryset(
            no_face_photos,
            request,
            view=self,
        )
        face_response = paginator.get_paginated_response(
            DetectedFaceSerializer(
                page,
                many=True,
                context={"request": request},
            ).data
        )
        photo_response = no_face_paginator.get_paginated_response(
            MediaAssetSerializer(
                no_face_page,
                many=True,
                context={"request": request},
            ).data
        )
        return Response(
            {
                **face_response.data,
                "photos_without_faces": photo_response.data,
            }
        )


class EventPeoplePhotoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id, photo_id):
        event = _event_for_request(request, event_id)
        _require_active_consent(event)
        try:
            photo = Photo.objects.get(
                pk=photo_id,
                event=event,
                is_deleted=False,
            )
        except Photo.DoesNotExist as exc:
            raise Http404 from exc
        group_names = _group_names(event)
        faces = (
            DetectedFace.objects.filter(
                event=event,
                photo=photo,
                pipeline_version=settings.AI_FACE_MODEL_VERSION,
            )
            .prefetch_related("group_assignments__group")
            .order_by("ordinal")
        )
        results = []
        for face in faces:
            assignment = next(iter(face.group_assignments.all()), None)
            results.append(
                {
                    "id": str(face.pk),
                    "bbox": face.bbox,
                    "confidence": face.confidence,
                    "thumbnail_url": request.build_absolute_uri(
                        f"/api/events/{event.pk}/face-previews/{face.pk}/"
                    ),
                    "group_id": str(assignment.group_id) if assignment else None,
                    "group_name": (
                        group_names.get(assignment.group_id)
                        if assignment else None
                    ),
                }
            )
        return Response(
            {
                "id": str(photo.pk),
                "original_filename": photo.original_filename,
                "uploaded_at": photo.uploaded_at,
                "width": photo.width,
                "height": photo.height,
                "image_url": request.build_absolute_uri(
                    f"/api/events/{event.pk}/media/{photo.pk}/file/"
                ),
                "thumbnail_url": request.build_absolute_uri(
                    f"/api/events/{event.pk}/media/{photo.pk}/thumbnail/"
                ),
                "faces": results,
            }
        )


class EventPeopleAssignView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, manage=True)
        _require_active_consent(event)
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Provide face ids and an optional target group in an object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        face_ids = request.data.get("detected_face_ids")
        target_id = request.data.get("group_id")
        name = request.data.get("display_name", "")
        if (
            not isinstance(face_ids, list)
            or not face_ids
            or len(face_ids) > 100
            or not isinstance(name, str)
            or len(name.strip()) > 120
        ):
            return Response(
                {"detail": "Provide 1 to 100 face ids and an optional valid display_name."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            face_ids = [uuid.UUID(str(face_id)) for face_id in face_ids]
            target_id = uuid.UUID(str(target_id)) if target_id else None
        except (TypeError, ValueError, AttributeError):
            return Response(
                {"detail": "Provide valid face and group ids."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(set(face_ids)) != len(face_ids):
            return Response(
                {"detected_face_ids": "Do not repeat a face id."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            faces = list(
                DetectedFace.objects.select_for_update().filter(
                    event=event,
                    pipeline_version=settings.AI_FACE_MODEL_VERSION,
                    pk__in=face_ids,
                    photo__is_deleted=False,
                    group_assignments__isnull=True,
                ).select_related("photo")
            )
            if len(faces) != len(face_ids):
                return Response(
                    {"detected_face_ids": "Every selected face must be unassigned in this event."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if target_id:
                group = _group_for_event(event, target_id)
            else:
                group = PersonGroup.objects.create(
                    studio=event.studio,
                    event=event,
                    display_name=name.strip(),
                    pipeline_version=settings.AI_FACE_MODEL_VERSION,
                    is_confirmed=True,
                )
            PersonGroupFace.objects.bulk_create(
                [
                    PersonGroupFace(
                        studio=event.studio,
                        event=event,
                        group=group,
                        face=face,
                    )
                    for face in faces
                ]
            )
            group.is_confirmed = True
            if not group.cover_face_id:
                group.cover_face = max(faces, key=lambda face: face.confidence)
            group.save(update_fields=["is_confirmed", "cover_face", "updated_at"])
            record_group_change(
                event,
                request.user,
                "unassigned_faces_assigned",
                f"Assigned {len(faces)} previously unassigned face detections.",
            )
        return Response(
            PersonGroupSummarySerializer(
                _annotate_group(group),
                context={"request": request, "group_numbers": _group_numbers(event)},
            ).data,
            status=status.HTTP_201_CREATED if not target_id else status.HTTP_200_OK,
        )


class EventPeopleBulkActionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, manage=True)
        _require_active_consent(event)
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Provide group ids and an action in an object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        group_ids = request.data.get("group_ids")
        action = request.data.get("action")
        if (
            not isinstance(group_ids, list)
            or not group_ids
            or len(group_ids) > 100
            or not isinstance(action, str)
            or action not in {"confirm", "mark_review", "hide", "restore"}
        ):
            return Response(
                {"detail": "Provide up to 100 group ids and a supported action."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            group_ids = [uuid.UUID(str(group_id)) for group_id in group_ids]
        except (TypeError, ValueError, AttributeError):
            return Response(
                {"group_ids": "Provide valid group ids."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(set(group_ids)) != len(group_ids):
            return Response(
                {"group_ids": "Do not repeat a group id."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            groups = list(
                PersonGroup.objects.select_for_update().filter(
                    event=event,
                    pipeline_version=settings.AI_FACE_MODEL_VERSION,
                    pk__in=group_ids,
                )
            )
            if len(groups) != len(group_ids):
                raise Http404
            updates = {
                "confirm": {"is_confirmed": True},
                "mark_review": {"is_confirmed": False},
                "hide": {"is_hidden": True},
                "restore": {"is_hidden": False},
            }[action]
            PersonGroup.objects.filter(pk__in=group_ids).update(
                **updates,
                updated_at=timezone.now(),
            )
            record_group_change(
                event,
                request.user,
                f"groups_{action}",
                f"Applied {action.replace('_', ' ')} to {len(groups)} groups.",
            )
        return Response({"updated": len(groups), "action": action})


class PersonGroupMergeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, event_id):
        event = _event_for_request(request, event_id, manage=True)
        _require_active_consent(event)
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Provide group ids in an object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target_id = request.data.get("target_group_id")
        source_ids = request.data.get("source_group_ids")
        if (
            not isinstance(source_ids, list)
            or not source_ids
            or len(source_ids) > 100
            or not target_id
        ):
            return Response(
                {"detail": "Provide a target and between 1 and 100 source group ids."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            target_id = uuid.UUID(str(target_id))
            source_ids = [uuid.UUID(str(group_id)) for group_id in source_ids]
        except (TypeError, ValueError, AttributeError):
            return Response(
                {"detail": "Provide valid group ids."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(set(source_ids)) != len(source_ids):
            return Response(
                {"source_group_ids": "Do not repeat a source group."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        groups = list(
            PersonGroup.objects.filter(
                event=event,
                pipeline_version=settings.AI_FACE_MODEL_VERSION,
                pk__in=[target_id, *source_ids],
            )
        )
        group_map = {str(group.pk): group for group in groups}
        target = group_map.get(str(target_id))
        sources = [group_map.get(str(group_id)) for group_id in source_ids]
        if target is None or any(group is None for group in sources) or target in sources:
            raise Http404
        with transaction.atomic():
            target.is_confirmed = True
            target.save(update_fields=["is_confirmed", "updated_at"])
            for source in sources:
                PersonGroupFace.objects.filter(group=source).update(
                    group=target,
                    updated_at=timezone.now(),
                )
                source.is_hidden = True
                source.is_confirmed = True
                source.cover_face = None
                source.save(
                    update_fields=[
                        "is_hidden",
                        "is_confirmed",
                        "cover_face",
                        "updated_at",
                    ]
                )
            if not target.cover_face_id:
                cover = (
                    PersonGroupFace.objects.filter(group=target)
                    .select_related("face")
                    .order_by("-face__confidence")
                    .first()
                )
                if cover:
                    target.cover_face = cover.face
                    target.save(update_fields=["cover_face", "updated_at"])
            record_group_change(
                event,
                request.user,
                "groups_merged",
                f"Merged {len(sources)} groups into one group.",
            )
        return Response(
            PersonGroupSerializer(
                target,
                context={"request": request},
            ).data
        )


class PersonGroupSplitView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, event_id, group_id):
        event = _event_for_request(request, event_id, manage=True)
        _require_active_consent(event)
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Provide face ids in an object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            group = PersonGroup.objects.get(
                pk=group_id,
                event=event,
                pipeline_version=settings.AI_FACE_MODEL_VERSION,
            )
        except PersonGroup.DoesNotExist as exc:
            raise Http404 from exc
        face_ids = request.data.get("detected_face_ids")
        name = request.data.get("display_name", "")
        if (
            not isinstance(face_ids, list)
            or not face_ids
            or len(face_ids) > 100
            or not isinstance(name, str)
            or len(name.strip()) > 120
        ):
            return Response(
                {
                    "detail": (
                        "Provide 1 to 100 detected_face_ids and an optional valid "
                        "display_name."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            face_ids = [uuid.UUID(str(face_id)) for face_id in face_ids]
        except (TypeError, ValueError, AttributeError):
            return Response(
                {"detected_face_ids": "Provide valid face ids."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(set(face_ids)) != len(face_ids):
            return Response(
                {"detected_face_ids": "Do not repeat a face id."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        assignments = list(
            PersonGroupFace.objects.filter(
                event=event,
                group=group,
                face_id__in=face_ids,
            ).select_related("face")
        )
        if len(assignments) != len(set(map(str, face_ids))):
            return Response(
                {"detected_face_ids": "Every selected face must belong to this group."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            group.is_confirmed = True
            group.save(update_fields=["is_confirmed", "updated_at"])
            new_group = PersonGroup.objects.create(
                studio=event.studio,
                event=event,
                display_name=name.strip(),
                pipeline_version=group.pipeline_version,
                is_confirmed=True,
            )
            PersonGroupFace.objects.filter(
                pk__in=[assignment.pk for assignment in assignments]
            ).update(
                group=new_group,
                updated_at=timezone.now(),
            )
            new_group.cover_face = max(
                (assignment.face for assignment in assignments),
                key=lambda face: face.confidence,
            )
            new_group.save(update_fields=["cover_face", "updated_at"])
            selected_face_ids = {assignment.face_id for assignment in assignments}
            remaining = (
                PersonGroupFace.objects.filter(group=group)
                .select_related("face")
                .order_by("-face__confidence")
                .first()
            )
            if remaining is None:
                group.delete()
            elif group.cover_face_id in selected_face_ids:
                group.cover_face = remaining.face
                group.save(update_fields=["cover_face", "updated_at"])
            record_group_change(
                event,
                request.user,
                "group_split",
                f"Split {len(assignments)} face detections into a new group.",
            )
        return Response(
            PersonGroupSerializer(
                new_group,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )


class PersonGroupFaceView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, event_id, group_id, face_id):
        event = _event_for_request(request, event_id, manage=True)
        _require_active_consent(event)
        try:
            group = PersonGroup.objects.get(
                pk=group_id,
                event=event,
                pipeline_version=settings.AI_FACE_MODEL_VERSION,
            )
            face = DetectedFace.objects.get(
                pk=face_id,
                event=event,
                pipeline_version=settings.AI_FACE_MODEL_VERSION,
            )
        except (PersonGroup.DoesNotExist, DetectedFace.DoesNotExist) as exc:
            raise Http404 from exc
        with transaction.atomic():
            assignment, created = PersonGroupFace.objects.get_or_create(
                face=face,
                defaults={
                    "studio": event.studio,
                    "event": event,
                    "group": group,
                },
            )
            if not created and assignment.group_id != group.pk:
                previous_group = assignment.group
                assignment.group = group
                assignment.save(update_fields=["group", "updated_at"])
                previous_group.is_confirmed = True
                if previous_group.cover_face_id == face.pk:
                    replacement = (
                        PersonGroupFace.objects.filter(group=previous_group)
                        .exclude(face=face)
                        .select_related("face")
                        .order_by("-face__confidence")
                        .first()
                    )
                    previous_group.cover_face = (
                        replacement.face if replacement else None
                    )
                    previous_group.save(
                        update_fields=["cover_face", "is_confirmed", "updated_at"]
                    )
            group.is_confirmed = True
            group.save(update_fields=["is_confirmed", "updated_at"])
            if not group.cover_face_id:
                group.cover_face = face
                group.save(update_fields=["cover_face", "updated_at"])
            record_group_change(
                event,
                request.user,
                "face_moved",
                "A face detection was assigned to a person group.",
            )
        return Response(
            PersonGroupSerializer(group, context={"request": request}).data
        )

    def delete(self, request, event_id, group_id, face_id):
        event = _event_for_request(request, event_id, manage=True)
        _require_active_consent(event)
        try:
            group = PersonGroup.objects.get(pk=group_id, event=event)
            assignment = PersonGroupFace.objects.select_related("face").get(
                event=event,
                group=group,
                face_id=face_id,
            )
        except (PersonGroup.DoesNotExist, PersonGroupFace.DoesNotExist) as exc:
            raise Http404 from exc
        with transaction.atomic():
            group = PersonGroup.objects.select_for_update().get(pk=group.pk)
            assignment = PersonGroupFace.objects.select_for_update().get(
                pk=assignment.pk
            )
            was_cover = group.cover_face_id == assignment.face_id
            assignment.delete()
            if was_cover:
                next_assignment = (
                    PersonGroupFace.objects.filter(group=group)
                    .select_related("face")
                    .order_by("-face__confidence")
                    .first()
                )
                group.cover_face = next_assignment.face if next_assignment else None
            group.is_confirmed = True
            if not PersonGroupFace.objects.filter(group=group).exists():
                group.delete()
            else:
                group.save(update_fields=["cover_face", "updated_at"])
            record_group_change(
                event,
                request.user,
                "face_removed",
                "A face detection was removed from its person group.",
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventFacePreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, event_id, face_id):
        event = _event_for_request(request, event_id)
        _require_active_consent(event)
        try:
            face = DetectedFace.objects.select_related("photo").get(
                pk=face_id,
                event=event,
                photo__is_deleted=False,
            )
        except DetectedFace.DoesNotExist as exc:
            raise Http404 from exc
        try:
            preview = render_face_preview(face)
        except FacePreviewError as exc:
            logger.exception("Could not create face preview for %s", face.pk)
            raise Http404 from exc
        response = HttpResponse(preview, content_type="image/jpeg")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = 'inline; filename="face-preview.jpg"'
        return response
