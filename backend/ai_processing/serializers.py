"""Photographer-only serializers; encrypted face features are never serialized."""

from rest_framework import serializers

from ai_processing.models import (
    DetectedFace,
    EventFaceConsent,
    FaceProcessingJob,
    FaceProcessingJobPhoto,
    PersonGroup,
    PersonGroupFace,
)


class EventFaceConsentSerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = EventFaceConsent
        fields = ["is_active", "confirmed_at", "notice_version", "revoked_at"]
        read_only_fields = fields


class FaceProcessingJobPhotoSerializer(serializers.ModelSerializer):
    original_filename = serializers.CharField(source="photo.original_filename")
    photo_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = FaceProcessingJobPhoto
        fields = [
            "id",
            "photo_id",
            "original_filename",
            "status",
            "detected_face_count",
            "attempt_count",
            "error_message",
            "started_at",
            "completed_at",
        ]
        read_only_fields = fields


class FaceProcessingJobSerializer(serializers.ModelSerializer):
    progress_percent = serializers.IntegerField(read_only=True)
    photo_items = FaceProcessingJobPhotoSerializer(many=True, read_only=True)

    class Meta:
        model = FaceProcessingJob
        fields = [
            "id",
            "event",
            "status",
            "pipeline_version",
            "total_photos",
            "completed_photos",
            "failed_photos",
            "detected_faces",
            "progress_percent",
            "cancel_requested",
            "started_at",
            "completed_at",
            "error_message",
            "created_at",
            "photo_items",
        ]
        read_only_fields = fields


class DetectedFaceSerializer(serializers.ModelSerializer):
    photo_id = serializers.UUIDField(read_only=True)
    original_filename = serializers.CharField(
        source="photo.original_filename",
        read_only=True,
    )
    thumbnail_url = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    image_width = serializers.IntegerField(source="photo.width", read_only=True)
    image_height = serializers.IntegerField(source="photo.height", read_only=True)

    class Meta:
        model = DetectedFace
        fields = [
            "id",
            "photo_id",
            "original_filename",
            "bbox",
            "confidence",
            "thumbnail_url",
            "image_url",
            "image_width",
            "image_height",
        ]
        read_only_fields = fields

    def get_thumbnail_url(self, face):
        request = self.context.get("request")
        path = f"/api/events/{face.event_id}/face-previews/{face.pk}/"
        return request.build_absolute_uri(path) if request else path

    def get_image_url(self, face):
        request = self.context.get("request")
        path = f"/api/events/{face.event_id}/media/{face.photo_id}/file/"
        return request.build_absolute_uri(path) if request else path


class PersonGroupFaceSerializer(serializers.ModelSerializer):
    face = DetectedFaceSerializer(read_only=True)

    class Meta:
        model = PersonGroupFace
        fields = ["face"]
        read_only_fields = fields


class PersonGroupSerializer(serializers.ModelSerializer):
    faces = serializers.SerializerMethodField()
    face_count = serializers.SerializerMethodField()
    cover_face_id = serializers.UUIDField(read_only=True, allow_null=True)
    cover_thumbnail_url = serializers.SerializerMethodField()
    photo_count = serializers.IntegerField(read_only=True)
    review_status = serializers.SerializerMethodField()
    person_name = serializers.SerializerMethodField()

    class Meta:
        model = PersonGroup
        fields = [
            "id",
            "display_name",
            "person_name",
            "pipeline_version",
            "is_hidden",
            "is_confirmed",
            "review_status",
            "face_count",
            "photo_count",
            "cover_face_id",
            "cover_thumbnail_url",
            "faces",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_faces(self, group):
        assignments = group.face_assignments.select_related(
            "face",
            "face__photo",
        ).order_by("face__photo__uploaded_at", "face__ordinal")
        return DetectedFaceSerializer(
            [assignment.face for assignment in assignments],
            many=True,
            context=self.context,
        ).data

    def get_face_count(self, group):
        if hasattr(group, "annotated_face_count"):
            return group.annotated_face_count
        return group.face_assignments.count()

    def get_review_status(self, group):
        if group.is_hidden:
            return "hidden"
        return "confirmed" if group.is_confirmed else "review"

    def get_person_name(self, group):
        if group.display_name:
            return group.display_name
        group_number = self.context.get("group_numbers", {}).get(group.pk)
        return f"Person {group_number}" if group_number else "Person"

    def get_cover_thumbnail_url(self, group):
        if not group.cover_face_id:
            return None
        request = self.context.get("request")
        path = f"/api/events/{group.event_id}/face-previews/{group.cover_face_id}/"
        return request.build_absolute_uri(path) if request else path


class PersonGroupSummarySerializer(PersonGroupSerializer):
    class Meta(PersonGroupSerializer.Meta):
        fields = [
            "id",
            "display_name",
            "person_name",
            "pipeline_version",
            "is_hidden",
            "is_confirmed",
            "review_status",
            "face_count",
            "photo_count",
            "cover_face_id",
            "cover_thumbnail_url",
            "created_at",
            "updated_at",
        ]
