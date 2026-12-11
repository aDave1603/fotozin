from django.contrib import admin

from galleries.models import (
    CustomerSelfieSearch,
    DownloadLog,
    FavoritePhoto,
    Photo,
    PhotoMatch,
    UploadBatch,
    UploadBatchFile,
)


@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = (
        "original_filename",
        "event",
        "studio",
        "media_type",
        "processing_status",
        "is_published",
        "is_deleted",
        "uploaded_at",
    )
    list_filter = ("media_type", "processing_status", "is_published", "is_deleted")
    search_fields = ("original_filename", "event__title", "studio__name")
    readonly_fields = ("created_at", "updated_at", "uploaded_at")
    exclude = ("image_file", "thumbnail_file")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(UploadBatch)
class UploadBatchAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "event",
        "studio",
        "uploaded_by",
        "total_files",
        "successful_files",
        "failed_files",
        "status",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("event__title", "studio__name", "uploaded_by__email")
    readonly_fields = ("created_at", "updated_at", "started_at", "completed_at")


@admin.register(UploadBatchFile)
class UploadBatchFileAdmin(admin.ModelAdmin):
    list_display = (
        "original_filename",
        "batch",
        "status",
        "media_asset",
    )
    list_filter = ("status",)
    search_fields = ("original_filename", "batch__event__title", "error_message")
    readonly_fields = ("id",)


@admin.register(CustomerSelfieSearch)
class CustomerSelfieSearchAdmin(admin.ModelAdmin):
    list_display = ("event", "customer", "status", "matched_count", "created_at")


@admin.register(PhotoMatch)
class PhotoMatchAdmin(admin.ModelAdmin):
    list_display = ("search", "photo", "similarity_score")


@admin.register(FavoritePhoto)
class FavoritePhotoAdmin(admin.ModelAdmin):
    list_display = ("event", "photo", "customer", "created_at")


@admin.register(DownloadLog)
class DownloadLogAdmin(admin.ModelAdmin):
    list_display = ("event", "photo", "customer", "ip_address", "created_at")
