"""DRF serializers for event management, settings, and public gallery access."""

from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from accounts.models import Studio
from common.permissions import accessible_studios
from events.models import (
    Event,
    EventAccessType,
    EventSettings,
    EventStatus,
)
from events.permissions import EVENT_MANAGEMENT_ROLES, has_studio_role


class EventSettingsSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        required=False,
        min_length=8,
        trim_whitespace=False,
    )

    class Meta:
        model = EventSettings
        fields = [
            "id",
            "event",
            "access_type",
            "password",
            "expiry_date",
            "allow_download",
            "allow_ai_people",
            "face_processing_enabled",
            "allow_video_view",
            "allow_gallery_view",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "event",
            "face_processing_enabled",
            "created_at",
            "updated_at",
        ]

    def validate_expiry_date(self, value):
        if value and value <= timezone.now():
            raise serializers.ValidationError("Expiry must be a future date and time.")
        return value

    def validate(self, attrs):
        if "face_processing_enabled" in self.initial_data:
            raise serializers.ValidationError(
                {
                    "face_processing_enabled": (
                        "Use the event face-processing consent endpoint to enable or "
                        "disable processing."
                    )
                }
            )
        access_type = attrs.get(
            "access_type",
            self.instance.access_type if self.instance else EventAccessType.PUBLIC_LINK,
        )
        password = attrs.get("password")
        existing_password = bool(self.instance and self.instance.password_hash)
        if password and access_type != EventAccessType.PASSWORD_PROTECTED:
            raise serializers.ValidationError(
                {"password": "Set password-protected access before setting a password."}
            )
        if (
            access_type == EventAccessType.PASSWORD_PROTECTED
            and not password
            and not existing_password
        ):
            raise serializers.ValidationError(
                {"password": "A password is required for password-protected access."}
            )
        return attrs

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        access_type = validated_data.get("access_type", instance.access_type)
        if access_type == EventAccessType.PUBLIC_LINK:
            instance.password_hash = ""
        elif password:
            instance.set_password(password)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance


class StudioSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Studio
        fields = ["id", "name", "slug"]


class EventSerializer(serializers.ModelSerializer):
    studio = StudioSummarySerializer(read_only=True)
    studio_id = serializers.UUIDField(write_only=True, required=False)
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)
    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
        allow_null=True,
    )
    settings = EventSettingsSerializer(read_only=True)
    slug = serializers.SlugField(max_length=220, required=False)

    class Meta:
        model = Event
        fields = [
            "id",
            "studio",
            "studio_id",
            "title",
            "slug",
            "public_token",
            "event_type",
            "description",
            "event_date",
            "location",
            "cover_image",
            "status",
            "created_by",
            "created_by_email",
            "settings",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "public_token",
            "status",
            "created_by",
            "created_by_email",
            "settings",
            "created_at",
            "updated_at",
        ]

    def validate_studio_id(self, value):
        request = self.context["request"]
        try:
            studio = accessible_studios(request.user).get(
                pk=value,
                is_active=True,
            )
        except Studio.DoesNotExist as exc:
            raise PermissionDenied("The selected studio is not accessible.") from exc
        if not has_studio_role(
            request.user,
            studio,
            EVENT_MANAGEMENT_ROLES,
        ):
            raise PermissionDenied("You cannot create events in this studio.")
        return studio

    def validate(self, attrs):
        if self.instance and "studio_id" in self.initial_data:
            raise serializers.ValidationError(
                {"studio_id": "An event cannot be moved to another studio."}
            )
        studio = attrs.get("studio_id")
        if studio:
            attrs["studio"] = studio
            attrs.pop("studio_id")
        elif not self.instance:
            raise serializers.ValidationError(
                {"studio_id": "Select an accessible studio for this event."}
            )

        slug = attrs.get("slug")
        if slug and studio:
            existing = Event.objects.filter(studio=studio, slug=slug)
            if existing.exists():
                raise serializers.ValidationError(
                    {"slug": "This event slug is already in use for the selected studio."}
                )
        elif slug and self.instance:
            existing = Event.objects.filter(
                studio=self.instance.studio,
                slug=slug,
            ).exclude(pk=self.instance.pk)
            if existing.exists():
                raise serializers.ValidationError(
                    {"slug": "This event slug is already in use for this studio."}
                )
        return attrs


class PublicEventSerializer(serializers.ModelSerializer):
    cover_image = serializers.ImageField(read_only=True)
    studio_name = serializers.CharField(source="studio.name", read_only=True)
    studio_tagline = serializers.CharField(source="studio.tagline", read_only=True)
    studio_website = serializers.URLField(source="studio.website", read_only=True)
    studio_logo_url = serializers.SerializerMethodField()
    allow_download = serializers.BooleanField(
        source="settings.allow_download",
        read_only=True,
    )
    allow_people = serializers.SerializerMethodField()
    allow_videos = serializers.BooleanField(
        source="settings.allow_video_view",
        read_only=True,
    )

    class Meta:
        model = Event
        fields = [
            "title",
            "event_type",
            "event_date",
            "location",
            "cover_image",
            "studio_name",
            "studio_tagline",
            "studio_website",
            "studio_logo_url",
            "allow_download",
            "allow_people",
            "allow_videos",
        ]

    def get_studio_logo_url(self, event):
        if not event.studio.logo:
            return None
        request = self.context.get("request")
        url = event.studio.logo.url
        return request.build_absolute_uri(url) if request else url

    def get_allow_people(self, event):
        if not (
            event.settings.allow_ai_people
            and event.settings.face_processing_enabled
        ):
            return False
        try:
            return event.face_processing_consent.revoked_at is None
        except ObjectDoesNotExist:
            return False
