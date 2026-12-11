from django.contrib import admin

from ai_processing.models import (
    EventFaceConsent,
    FaceProcessingJob,
    PersonGroup,
    PersonGroupAuditLog,
)


@admin.register(EventFaceConsent)
class EventFaceConsentAdmin(admin.ModelAdmin):
    list_display = (
        "event",
        "confirmed_by",
        "confirmed_at",
        "notice_version",
        "revoked_at",
    )
    list_filter = ("notice_version", "confirmed_at", "revoked_at")
    search_fields = ("event__title", "confirmed_by__email")
    readonly_fields = tuple(field.name for field in EventFaceConsent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(FaceProcessingJob)
class FaceProcessingJobAdmin(admin.ModelAdmin):
    list_display = (
        "event",
        "studio",
        "status",
        "total_photos",
        "completed_photos",
        "failed_photos",
        "detected_faces",
        "created_at",
    )
    list_filter = ("status", "pipeline_version", "created_at")
    search_fields = ("event__title", "studio__name", "created_by__email")
    readonly_fields = tuple(field.name for field in FaceProcessingJob._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PersonGroup)
class PersonGroupAdmin(admin.ModelAdmin):
    list_display = ("event", "display_name", "is_hidden", "is_confirmed", "created_at")
    list_filter = ("is_hidden", "is_confirmed", "pipeline_version", "created_at")
    search_fields = ("event__title", "display_name")


@admin.register(PersonGroupAuditLog)
class PersonGroupAuditLogAdmin(admin.ModelAdmin):
    list_display = ("event", "actor", "action", "created_at")
    list_filter = ("action", "created_at")
    search_fields = ("event__title", "actor__email", "summary")
    readonly_fields = tuple(field.name for field in PersonGroupAuditLog._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
