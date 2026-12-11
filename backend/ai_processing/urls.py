"""Private photographer API routes for face processing and people groups."""

from django.urls import path

from ai_processing.views import (
    EventFaceConsentView,
    EventFacePreviewView,
    EventFaceProcessingView,
    EventPeopleListView,
    EventPeopleAssignView,
    EventPeopleBulkActionView,
    EventPeoplePhotoView,
    EventUnassignedFacesView,
    FaceProcessingJobActionView,
    PersonGroupDetailView,
    PersonGroupFaceView,
    PersonGroupMergeView,
    PersonGroupPhotosView,
    PersonGroupSplitView,
)

app_name = "ai_processing"

urlpatterns = [
    path(
        "events/<uuid:event_id>/face-processing/",
        EventFaceProcessingView.as_view(),
        name="event-face-processing",
    ),
    path(
        "events/<uuid:event_id>/face-processing/consent/",
        EventFaceConsentView.as_view(),
        name="event-face-consent",
    ),
    path(
        "ai-processing/jobs/<uuid:job_id>/<str:action>/",
        FaceProcessingJobActionView.as_view(),
        name="face-processing-job-action",
    ),
    path(
        "events/<uuid:event_id>/people/merge/",
        PersonGroupMergeView.as_view(),
        name="person-group-merge",
    ),
    path(
        "events/<uuid:event_id>/people/bulk/",
        EventPeopleBulkActionView.as_view(),
        name="event-people-bulk",
    ),
    path(
        "events/<uuid:event_id>/people/assign/",
        EventPeopleAssignView.as_view(),
        name="event-people-assign",
    ),
    path(
        "events/<uuid:event_id>/people/unassigned/",
        EventUnassignedFacesView.as_view(),
        name="event-people-unassigned",
    ),
    path(
        "events/<uuid:event_id>/people/photos/<uuid:photo_id>/",
        EventPeoplePhotoView.as_view(),
        name="event-people-photo",
    ),
    path(
        "events/<uuid:event_id>/people/",
        EventPeopleListView.as_view(),
        name="event-people-list",
    ),
    path(
        "events/<uuid:event_id>/people/<uuid:group_id>/photos/",
        PersonGroupPhotosView.as_view(),
        name="person-group-photos",
    ),
    path(
        "events/<uuid:event_id>/people/<uuid:group_id>/split/",
        PersonGroupSplitView.as_view(),
        name="person-group-split",
    ),
    path(
        "events/<uuid:event_id>/people/<uuid:group_id>/faces/<uuid:face_id>/",
        PersonGroupFaceView.as_view(),
        name="person-group-face",
    ),
    path(
        "events/<uuid:event_id>/people/<uuid:group_id>/",
        PersonGroupDetailView.as_view(),
        name="person-group-detail",
    ),
    path(
        "events/<uuid:event_id>/face-previews/<uuid:face_id>/",
        EventFacePreviewView.as_view(),
        name="event-face-preview",
    ),
]
