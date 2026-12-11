"""URL routes for authentication, user profiles, and studio tenancy."""

from django.urls import path

from accounts.views import (
    AdminRolePingView,
    ChangePasswordView,
    CustomTokenObtainPairView,
    CustomTokenRefreshView,
    LogoutView,
    MeView,
    MyStudioView,
    PhotographerRegisterView,
)

app_name = "accounts"

urlpatterns = [
    path("register/", PhotographerRegisterView.as_view(), name="register"),
    path("login/", CustomTokenObtainPairView.as_view(), name="login"),
    path("token/refresh/", CustomTokenRefreshView.as_view(), name="token-refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("profile/", MeView.as_view(), name="profile"),
    path("change-password/", ChangePasswordView.as_view(), name="change-password"),
    path("studio/", MyStudioView.as_view(), name="my-studio"),
    path("admin-check/", AdminRolePingView.as_view(), name="admin-check"),
]
