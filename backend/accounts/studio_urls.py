"""Routes for studio and studio-membership management."""

from django.urls import path

from accounts.studio_views import (
    StudioDetailView,
    StudioListCreateView,
    StudioMemberDetailView,
    StudioMembersView,
)

app_name = "studios"

urlpatterns = [
    path("", StudioListCreateView.as_view(), name="studio-list"),
    path("<uuid:studio_id>/", StudioDetailView.as_view(), name="studio-detail"),
    path("<uuid:studio_id>/members/", StudioMembersView.as_view(), name="studio-members"),
    path(
        "<uuid:studio_id>/members/<uuid:member_id>/",
        StudioMemberDetailView.as_view(),
        name="studio-member-detail",
    ),
]
