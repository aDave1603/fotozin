from django.urls import path

from analytics.views import (
    EventAnalyticsView,
    PhotographerStudioOverviewView,
    RecentActivityView,
    SuperAdminAnalyticsView,
    SuperAdminOverviewView,
    SuperAdminPhotographerListView,
    SuperAdminStudioDetailView,
    SuperAdminStudioListView,
)

app_name = "analytics"

urlpatterns = [
    path("admin/overview/", SuperAdminOverviewView.as_view(), name="admin-overview"),
    path("admin/registration-revenue/", SuperAdminAnalyticsView.as_view(), name="admin-analytics"),
    path("admin/photographers/", SuperAdminPhotographerListView.as_view(), name="admin-photographers"),
    path("admin/studios/", SuperAdminStudioListView.as_view(), name="admin-studios"),
    path("admin/studios/<uuid:studio_id>/", SuperAdminStudioDetailView.as_view(), name="admin-studio-detail"),
    path("studio/overview/", PhotographerStudioOverviewView.as_view(), name="studio-overview"),
    path("events/<uuid:event_id>/", EventAnalyticsView.as_view(), name="event-analytics"),
    path("activity/", RecentActivityView.as_view(), name="recent-activity"),
]
