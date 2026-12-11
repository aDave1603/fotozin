"""API serializers for private media assets and upload batches."""

from urllib.parse import urlencode

from rest_framework import serializers

from galleries.models import Photo, UploadBatch, UploadBatchFile


class MediaAssetSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    thumbnail_url = serializers.SerializerMethodField()

    class Meta:
        model = Photo
        fields = [
            "id",
            "event",
            "original_filename",
            "file_size",
            "mime_type",
            "media_type",
            "width",
            "height",
            "duration",
            "uploaded_at",
            "processing_status",
            "is_published",
            "is_deleted",
            "file_url",
            "thumbnail_url",
        ]
        read_only_fields = fields

    def _url(self, asset, endpoint):
        request = self.context.get("request")
        url = f"/api/events/{asset.event_id}/media/{asset.pk}/{endpoint}/"
        return request.build_absolute_uri(url) if request else url

    def get_file_url(self, asset):
        return self._url(asset, "file")

    def get_thumbnail_url(self, asset):
        return self._url(asset, "thumbnail") if asset.thumbnail_file else None


class UploadBatchFileSerializer(serializers.ModelSerializer):
    media_asset = MediaAssetSerializer(read_only=True)

    class Meta:
        model = UploadBatchFile
        fields = [
            "id",
            "client_file_id",
            "original_filename",
            "status",
            "error_message",
            "media_asset",
        ]


class UploadBatchSerializer(serializers.ModelSerializer):
    files = UploadBatchFileSerializer(many=True, read_only=True)

    class Meta:
        model = UploadBatch
        fields = [
            "id",
            "event",
            "total_files",
            "successful_files",
            "failed_files",
            "status",
            "started_at",
            "completed_at",
            "created_at",
            "files",
        ]
        read_only_fields = fields


class PublicGalleryMediaSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    thumbnail_url = serializers.SerializerMethodField()

    class Meta:
        model = Photo
        fields = [
            "mime_type",
            "media_type",
            "width",
            "height",
            "duration",
            "file_url",
            "thumbnail_url",
        ]
        read_only_fields = fields

    def _url(self, asset, endpoint):
        request = self.context.get("request")
        token = self.context["public_token"]
        url = f"/api/events/public/{token}/media/{asset.pk}/{endpoint}/"
        guest_access_token = self.context.get("guest_access_token")
        if guest_access_token:
            url = f"{url}?{urlencode({'access': guest_access_token})}"
        return request.build_absolute_uri(url) if request else url

    def get_file_url(self, asset):
        return self._url(asset, "file")

    def get_thumbnail_url(self, asset):
        if not asset.thumbnail_file:
            return None
        return self._url(asset, "thumbnail")


class PublicPersonGroupSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    photo_count = serializers.IntegerField()
    cover_url = serializers.URLField(allow_null=True)
