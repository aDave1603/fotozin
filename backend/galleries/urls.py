"""Private photographer media API routes."""

from django.urls import path

from galleries.views import (
    EventMediaBatchCreateView,
    EventMediaBulkActionView,
    EventMediaDetailView,
    EventMediaFileView,
    EventMediaListView,
    EventMediaRestoreView,
    PublicGalleryMediaFileView,
    PublicGalleryMediaListView,
    PublicGalleryPersonCoverView,
    PublicGalleryPeopleListView,
    PublicGalleryPersonPhotosView,
    UploadBatchCompleteView,
    UploadBatchDetailView,
    UploadBatchFileView,
)

app_name = "galleries"

urlpatterns = [
    path(
        "events/public/<str:public_token>/media/",
        PublicGalleryMediaListView.as_view(),
        name="public-gallery-media-list",
    ),
    path(
        "events/public/<str:public_token>/people/",
        PublicGalleryPeopleListView.as_view(),
        name="public-gallery-people-list",
    ),
    path(
        "events/public/<str:public_token>/people/<str:group_token>/cover/",
        PublicGalleryPersonCoverView.as_view(),
        name="public-gallery-person-cover",
    ),
    path(
        "events/public/<str:public_token>/people/<str:group_token>/photos/",
        PublicGalleryPersonPhotosView.as_view(),
        name="public-gallery-person-photos",
    ),
    path(
        "events/public/<str:public_token>/media/<uuid:media_id>/<str:kind>/",
        PublicGalleryMediaFileView.as_view(),
        name="public-gallery-media-file",
    ),
    path(
        "events/<uuid:event_id>/media/",
        EventMediaListView.as_view(),
        name="event-media-list",
    ),
    path(
        "events/<uuid:event_id>/media/batches/",
        EventMediaBatchCreateView.as_view(),
        name="event-media-batch-create",
    ),
    path(
        "media/batches/<uuid:batch_id>/",
        UploadBatchDetailView.as_view(),
        name="media-batch-detail",
    ),
    path(
        "media/batches/<uuid:batch_id>/complete/",
        UploadBatchCompleteView.as_view(),
        name="media-batch-complete",
    ),
    path(
        "media/batches/<uuid:batch_id>/files/<uuid:file_id>/",
        UploadBatchFileView.as_view(),
        name="media-batch-file-upload",
    ),
    path(
        "events/<uuid:event_id>/media/bulk/",
        EventMediaBulkActionView.as_view(),
        name="event-media-bulk-action",
    ),
    path(
        "events/<uuid:event_id>/media/<uuid:media_id>/restore/",
        EventMediaRestoreView.as_view(),
        name="event-media-restore",
    ),
    path(
        "events/<uuid:event_id>/media/<uuid:media_id>/<str:kind>/",
        EventMediaFileView.as_view(),
        name="event-media-file",
    ),
    path(
        "events/<uuid:event_id>/media/<uuid:media_id>/",
        EventMediaDetailView.as_view(),
        name="event-media-detail",
    ),
]
