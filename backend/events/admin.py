from django.contrib import admin

from events.models import Event, EventParticipant, EventSettings


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "studio",
        "event_type",
        "event_date",
        "status",
        "created_by",
        "active_access_status",
    )
    list_filter = ("event_type", "status", "event_date", "studio")
    search_fields = (
        "title",
        "slug",
        "public_token",
        "studio__name",
        "created_by__email",
    )
    list_select_related = ("studio", "created_by", "settings")
    actions = None

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Gallery access")
    def active_access_status(self, obj):
        try:
            settings = obj.settings
        except EventSettings.DoesNotExist:
            return "Not configured"
        return "Active" if settings.is_gallery_available() else "Inactive"


@admin.register(EventSettings)
class EventSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "event",
        "studio",
        "access_type",
        "expiry_date",
        "allow_gallery_view",
        "is_active",
    )
    list_filter = ("access_type", "is_active", "allow_gallery_view")
    search_fields = ("event__title", "event__slug", "event__studio__name")
    list_select_related = ("event", "event__studio")
    exclude = ("password_hash",)

    @admin.display(description="Studio")
    def studio(self, obj):
        return obj.event.studio


@admin.register(EventParticipant)
class EventParticipantAdmin(admin.ModelAdmin):
    list_display = ("event", "customer", "guest_session_token", "joined_at")
