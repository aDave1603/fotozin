"""Tenant-scoped event management and public gallery access endpoints."""

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from events.public_access import issue_gallery_access, validate_gallery_access
from events.models import (
    Event,
    EventAccessType,
    EventSettings,
    EventStatus,
)
from events.permissions import (
    CanEditEvent,
    CanManageEvent,
    CanManageEventSettings,
    IsEventMember,
    accessible_events,
)
from events.serializers import (
    EventSerializer,
    EventSettingsSerializer,
    PublicEventSerializer,
)
from subscriptions.usage import (
    SubscriptionLimitExceeded,
    enforce_storage_limit,
    enforce_event_creation_limit,
)


class EventListCreateView(GenericAPIView):
    serializer_class = EventSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        events = accessible_events(self.request.user)
        studio_id = self.request.query_params.get("studio")
        if studio_id:
            events = events.filter(studio_id=studio_id)
        event_type = self.request.query_params.get("event_type")
        if event_type:
            events = events.filter(event_type=event_type)
        event_status = self.request.query_params.get("status")
        if event_status:
            events = events.filter(status=event_status)
        search = self.request.query_params.get("search", "").strip()
        if search:
            events = events.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(location__icontains=search)
            )
        return events

    def get(self, request):
        return Response(self.get_serializer(self.get_queryset(), many=True).data)

    @transaction.atomic
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            enforce_event_creation_limit(serializer.validated_data["studio"])
        except SubscriptionLimitExceeded as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        cover = serializer.validated_data.get("cover_image")
        if cover:
            try:
                enforce_storage_limit(serializer.validated_data["studio"], cover.size)
            except SubscriptionLimitExceeded as exc:
                return Response(
                    {"detail": str(exc)},
                    status=status.HTTP_409_CONFLICT,
                )
        event = serializer.save(created_by=request.user)
        return Response(
            self.get_serializer(event).data,
            status=status.HTTP_201_CREATED,
        )


class EventDetailView(GenericAPIView):
    serializer_class = EventSerializer

    def get_permissions(self):
        permissions = [IsAuthenticated()]
        if self.request.method in ("PUT", "PATCH"):
            permissions.append(CanEditEvent())
        elif self.request.method == "DELETE":
            permissions.append(CanManageEvent())
        else:
            permissions.append(IsEventMember())
        return permissions

    def get_event(self):
        try:
            event = accessible_events(self.request.user).get(pk=self.kwargs["event_id"])
        except Event.DoesNotExist as exc:
            raise Http404 from exc
        self.check_object_permissions(self.request, event)
        return event

    def get(self, request, event_id):
        return Response(self.get_serializer(self.get_event()).data)

    def put(self, request, event_id):
        return self._update(request, partial=False)

    def patch(self, request, event_id):
        return self._update(request, partial=True)

    @transaction.atomic
    def _update(self, request, partial):
        event = self.get_event()
        serializer = self.get_serializer(
            event,
            data=request.data,
            partial=partial,
        )
        serializer.is_valid(raise_exception=True)
        cover = serializer.validated_data.get("cover_image")
        old_cover = event.cover_image
        if cover:
            old_cover_size = (
                old_cover.size
                if old_cover
                and old_cover.name
                and old_cover.storage.exists(old_cover.name)
                else 0
            )
            try:
                enforce_storage_limit(
                    event.studio,
                    cover.size,
                    replacing_bytes=old_cover_size,
                )
            except SubscriptionLimitExceeded as exc:
                return Response(
                    {"detail": str(exc)},
                    status=status.HTTP_409_CONFLICT,
                )
        serializer.save()
        if cover and old_cover and old_cover.name:
            transaction.on_commit(
                lambda: old_cover.storage.delete(old_cover.name)
            )
        return Response(serializer.data)

    @transaction.atomic
    def delete(self, request, event_id):
        event = self.get_event()
        event.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventStatusActionView(GenericAPIView):
    serializer_class = EventSerializer
    permission_classes = [IsAuthenticated, CanManageEvent]
    action = None

    def post(self, request, event_id):
        action = self.action
        try:
            event = accessible_events(request.user).get(pk=event_id)
        except Event.DoesNotExist as exc:
            raise Http404 from exc
        self.check_object_permissions(request, event)

        if action == "publish":
            if event.status == EventStatus.ARCHIVED:
                raise ValidationError(
                    {"status": "Restore an archived event before publishing it."}
                )
            event.status = EventStatus.PUBLISHED
            event.is_public_gallery = event.settings.allow_gallery_view
        elif action == "unpublish":
            if event.status == EventStatus.ARCHIVED:
                raise ValidationError(
                    {"status": "Restore an archived event before unpublishing it."}
                )
            event.status = EventStatus.DRAFT
            event.is_public_gallery = False
        elif action == "archive":
            event.status = EventStatus.ARCHIVED
            event.is_public_gallery = False
        elif action == "restore":
            if event.status != EventStatus.ARCHIVED:
                raise ValidationError({"status": "Only archived events can be restored."})
            event.status = EventStatus.DRAFT
            event.is_public_gallery = False
        else:
            raise Http404

        event.save(update_fields=["status", "is_public_gallery", "updated_at"])
        return Response(self.get_serializer(event).data)


class EventSettingsView(GenericAPIView):
    serializer_class = EventSettingsSerializer

    def get_permissions(self):
        permissions = [IsAuthenticated()]
        if self.request.method in ("PUT", "PATCH"):
            permissions.append(CanManageEventSettings())
        else:
            permissions.append(IsEventMember())
        return permissions

    def get_event_and_settings(self):
        try:
            event = accessible_events(self.request.user).get(pk=self.kwargs["event_id"])
        except Event.DoesNotExist as exc:
            raise Http404 from exc
        self.check_object_permissions(self.request, event)
        settings_obj, _ = EventSettings.objects.get_or_create(event=event)
        return event, settings_obj

    def get(self, request, event_id):
        _, settings_obj = self.get_event_and_settings()
        return Response(self.get_serializer(settings_obj).data)

    def patch(self, request, event_id):
        _, settings_obj = self.get_event_and_settings()
        serializer = self.get_serializer(
            settings_obj,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def put(self, request, event_id):
        _, settings_obj = self.get_event_and_settings()
        serializer = self.get_serializer(settings_obj, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class PublicEventAccessView(APIView):
    """Public event metadata and short-lived anonymous gallery grants."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]

    def initial(self, request, *args, **kwargs):
        self.throttle_scope = (
            "gallery_password_verify"
            if self.request.method == "POST"
            else "public_gallery_access"
        )
        super().initial(request, *args, **kwargs)

    def get_event(self, public_token):
        try:
            event = Event.objects.select_related("studio").select_related(
                "settings"
            ).get(public_token=public_token)
        except Event.DoesNotExist as exc:
            raise Http404 from exc
        if not event.settings.is_gallery_available():
            raise Http404
        return event

    def _respond(self, event, request, password_verified=False):
        settings_obj = event.settings
        if settings_obj.access_type == EventAccessType.PASSWORD_PROTECTED:
            access_token = request.headers.get("X-Gallery-Access", "")
            existing_grant = validate_gallery_access(event, access_token)
            if existing_grant is None and not password_verified:
                return Response({"requires_password": True})
            if existing_grant is not None:
                password_verified = True
        access_token = request.headers.get("X-Gallery-Access", "")
        if not validate_gallery_access(event, access_token):
            access_token = issue_gallery_access(
                event,
                password_verified=password_verified,
            )
        response_data = PublicEventSerializer(
            event,
            context={"request": request},
        ).data
        response_data["requires_password"] = False
        response_data["guest_access_token"] = access_token
        response_data["access_expires_in"] = (
            settings.PUBLIC_GALLERY_ACCESS_TOKEN_MAX_AGE
        )
        qr_code = None
        qr_token = request.query_params.get("qr", "").strip()
        if qr_token:
            from events.models import EventQRCode

            qr_code = EventQRCode.objects.filter(
                event=event,
                qr_token=qr_token,
                is_active=True,
            ).first()
        from analytics.services import record_gallery_visit

        payload = validate_gallery_access(event, access_token)
        if payload:
            record_gallery_visit(
                event,
                payload["session_id"],
                qr_code=qr_code,
            )
        return Response(response_data)

    def get(self, request, public_token):
        event = self.get_event(public_token)
        return self._respond(event, request)

    def post(self, request, public_token):
        event = self.get_event(public_token)
        if event.settings.access_type == EventAccessType.PASSWORD_PROTECTED:
            password = request.data.get("password", "")
            if not password or not event.settings.check_password(password):
                raise PermissionDenied("Incorrect gallery password.")
            return self._respond(event, request, password_verified=True)
        return self._respond(event, request)
