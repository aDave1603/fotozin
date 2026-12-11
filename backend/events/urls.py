"""Event management and public event access routes."""

from django.urls import path

from events.views import (
    EventDetailView,
    EventListCreateView,
    EventSettingsView,
    EventStatusActionView,
    PublicEventAccessView,
)
from events.qr_views import (
    EventQRCodeDetailView,
    EventQRCodeImageView,
    EventQRCodeListCreateView,
    EventQRCodeRegenerateView,
    PublicQRCodeResolveView,
)

app_name = "events"

urlpatterns = [
    path("", EventListCreateView.as_view(), name="event-list"),
    path(
        "public/qr/<str:qr_token>/resolve/",
        PublicQRCodeResolveView.as_view(),
        name="public-qr-resolve",
    ),
    path(
        "public/<str:public_token>/",
        PublicEventAccessView.as_view(),
        name="event-public-access",
    ),
    path(
        "<uuid:event_id>/qr-codes/",
        EventQRCodeListCreateView.as_view(),
        name="event-qr-code-list",
    ),
    path(
        "<uuid:event_id>/qr-codes/<uuid:qr_code_id>/regenerate/",
        EventQRCodeRegenerateView.as_view(),
        name="event-qr-code-regenerate",
    ),
    path(
        "<uuid:event_id>/qr-codes/<uuid:qr_code_id>/image/",
        EventQRCodeImageView.as_view(),
        name="event-qr-code-image",
    ),
    path(
        "<uuid:event_id>/qr-codes/<uuid:qr_code_id>/",
        EventQRCodeDetailView.as_view(),
        name="event-qr-code-detail",
    ),
    path(
        "<uuid:event_id>/settings/",
        EventSettingsView.as_view(),
        name="event-settings",
    ),
    path(
        "<uuid:event_id>/publish/",
        EventStatusActionView.as_view(action="publish"),
        name="event-publish",
    ),
    path(
        "<uuid:event_id>/unpublish/",
        EventStatusActionView.as_view(action="unpublish"),
        name="event-unpublish",
    ),
    path(
        "<uuid:event_id>/archive/",
        EventStatusActionView.as_view(action="archive"),
        name="event-archive",
    ),
    path(
        "<uuid:event_id>/restore/",
        EventStatusActionView.as_view(action="restore"),
        name="event-restore",
    ),
    path("<uuid:event_id>/", EventDetailView.as_view(), name="event-detail"),
]
