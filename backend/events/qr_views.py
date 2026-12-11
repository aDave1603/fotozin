"""Authenticated QR-code management and public active-token resolution."""

from django.db import transaction
from django.http import FileResponse, Http404
from django.utils.text import slugify
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from events.models import Event, EventQRCode
from events.permissions import CanManageEventSettings, accessible_events
from events.qr_codes import (
    create_event_qr_code,
    public_gallery_url,
    regenerate_event_qr_code,
    update_event_qr_code,
)
from events.qr_serializers import (
    EventQRCodeCreateSerializer,
    EventQRCodeSerializer,
    EventQRCodeUpdateSerializer,
)


class EventQRCodeAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageEventSettings]

    def get_event(self, request, event_id):
        try:
            event = accessible_events(request.user).get(pk=event_id)
        except Event.DoesNotExist as exc:
            raise Http404 from exc
        self.check_object_permissions(request, event)
        return event

    def get_qr_code(self, event, qr_code_id):
        try:
            return EventQRCode.objects.get(pk=qr_code_id, event=event)
        except EventQRCode.DoesNotExist as exc:
            raise Http404 from exc


class EventQRCodeListCreateView(EventQRCodeAPIView):
    def get(self, request, event_id):
        event = self.get_event(request, event_id)
        qr_codes = EventQRCode.objects.filter(event=event)
        return Response(
            EventQRCodeSerializer(
                qr_codes,
                many=True,
                context={"request": request},
            ).data
        )

    def post(self, request, event_id):
        event = self.get_event(request, event_id)
        serializer = EventQRCodeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        options = dict(serializer.validated_data)
        create_another = options.pop("create_another")
        qr_code, created = create_event_qr_code(
            event,
            options,
            create_another=create_another,
        )
        return Response(
            EventQRCodeSerializer(
                qr_code,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class EventQRCodeDetailView(EventQRCodeAPIView):
    def get(self, request, event_id, qr_code_id):
        event = self.get_event(request, event_id)
        qr_code = self.get_qr_code(event, qr_code_id)
        return Response(
            EventQRCodeSerializer(qr_code, context={"request": request}).data
        )

    def patch(self, request, event_id, qr_code_id):
        event = self.get_event(request, event_id)
        qr_code = self.get_qr_code(event, qr_code_id)
        serializer = EventQRCodeUpdateSerializer(
            qr_code,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        qr_code = update_event_qr_code(qr_code, serializer.validated_data)
        return Response(
            EventQRCodeSerializer(qr_code, context={"request": request}).data
        )

    def delete(self, request, event_id, qr_code_id):
        event = self.get_event(request, event_id)
        qr_code = self.get_qr_code(event, qr_code_id)
        image_name = qr_code.qr_image.name
        image_storage = qr_code.qr_image.storage
        qr_code.delete()
        if image_name:
            transaction.on_commit(
                lambda: image_storage.delete(image_name)
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventQRCodeRegenerateView(EventQRCodeAPIView):
    def post(self, request, event_id, qr_code_id):
        event = self.get_event(request, event_id)
        qr_code = self.get_qr_code(event, qr_code_id)
        qr_code = regenerate_event_qr_code(qr_code)
        return Response(
            EventQRCodeSerializer(qr_code, context={"request": request}).data
        )


class EventQRCodeImageView(EventQRCodeAPIView):
    def get(self, request, event_id, qr_code_id):
        event = self.get_event(request, event_id)
        qr_code = self.get_qr_code(event, qr_code_id)
        if not qr_code.qr_image or not qr_code.qr_image.storage.exists(
            qr_code.qr_image.name
        ):
            raise NotFound("The QR image is not available.")
        try:
            image_file = qr_code.qr_image.open("rb")
        except OSError as exc:
            raise NotFound("The QR image is not available.") from exc
        is_download = request.query_params.get("download") == "true"
        filename = f"{slugify(event.title) or 'event'}-qr.png"
        response = FileResponse(
            image_file,
            as_attachment=is_download,
            filename=filename,
            content_type="image/png",
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class PublicQRCodeResolveView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_gallery_access"

    def get(self, _request, qr_token):
        try:
            qr_code = EventQRCode.objects.select_related(
                "event",
                "event__studio",
                "event__settings",
            ).get(qr_token=qr_token, is_active=True)
        except EventQRCode.DoesNotExist as exc:
            raise Http404 from exc
        if not qr_code.event.settings.is_gallery_available():
            raise Http404
        return Response({"gallery_url": public_gallery_url(qr_code.event)})
