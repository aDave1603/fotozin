"""Restricted serializers for photographer-managed event QR codes."""

from django.urls import reverse
from rest_framework import serializers

from events.models import EventQRCode
from events.qr_codes import public_gallery_url
from events.qr_validation import qr_colors_are_scannable


COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"
ERROR_CORRECTION_CHOICES = [choice[0] for choice in EventQRCode.ERROR_CORRECTION_LEVELS]


class EventQRCodeSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(source="event.title", read_only=True)
    gallery_url = serializers.SerializerMethodField()
    qr_image_url = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = EventQRCode
        fields = [
            "id",
            "event_title",
            "target_url",
            "gallery_url",
            "qr_image_url",
            "download_url",
            "box_size",
            "error_correction",
            "foreground_color",
            "background_color",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def _url(self, qr_code, name):
        request = self.context.get("request")
        url = reverse(
            name,
            kwargs={
                "event_id": qr_code.event_id,
                "qr_code_id": qr_code.pk,
            },
        )
        return request.build_absolute_uri(url) if request else url

    def get_gallery_url(self, qr_code):
        return public_gallery_url(qr_code.event)

    def get_qr_image_url(self, qr_code):
        return self._url(qr_code, "events:event-qr-code-image")

    def get_download_url(self, qr_code):
        return f"{self._url(qr_code, 'events:event-qr-code-image')}?download=true"


class EventQRCodeCreateSerializer(serializers.Serializer):
    box_size = serializers.IntegerField(min_value=4, max_value=16, default=10)
    error_correction = serializers.ChoiceField(
        choices=ERROR_CORRECTION_CHOICES,
        default="M",
    )
    foreground_color = serializers.RegexField(
        COLOR_PATTERN,
        default="#111827",
    )
    background_color = serializers.RegexField(
        COLOR_PATTERN,
        default="#FFFFFF",
    )
    create_another = serializers.BooleanField(
        required=False,
        default=False,
        write_only=True,
    )

    def validate(self, attrs):
        if not qr_colors_are_scannable(
            attrs["foreground_color"],
            attrs["background_color"],
        ):
            raise serializers.ValidationError(
                {
                    "foreground_color": (
                        "Choose colors with a contrast ratio of at least 4.5:1."
                    )
                }
            )
        return attrs


class EventQRCodeUpdateSerializer(serializers.Serializer):
    box_size = serializers.IntegerField(min_value=4, max_value=16, required=False)
    error_correction = serializers.ChoiceField(
        choices=ERROR_CORRECTION_CHOICES,
        required=False,
    )
    foreground_color = serializers.RegexField(
        COLOR_PATTERN,
        required=False,
    )
    background_color = serializers.RegexField(
        COLOR_PATTERN,
        required=False,
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one setting to update.")
        foreground = attrs.get(
            "foreground_color",
            self.instance.foreground_color,
        )
        background = attrs.get(
            "background_color",
            self.instance.background_color,
        )
        if not qr_colors_are_scannable(foreground, background):
            raise serializers.ValidationError(
                {
                    "foreground_color": (
                        "Choose colors with a contrast ratio of at least 4.5:1."
                    )
                }
            )
        return attrs
