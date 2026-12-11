"""Authentication, user profile, and tenant-scoped studio API views."""

from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.serializers import (
    ChangePasswordSerializer,
    CustomTokenObtainPairSerializer,
    PhotographerRegisterSerializer,
    PhotographerStudioSerializer,
    UserProfileSerializer,
)
from common.permissions import IsPhotographer, IsSuperAdmin


def _issue_tokens_for_user(user):
    refresh = CustomTokenObtainPairSerializer.get_token(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


class PhotographerRegisterView(APIView):
    """Public registration endpoint for photographers (creates User + Studio)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = PhotographerRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        tokens = _issue_tokens_for_user(user)
        return Response(
            {
                **tokens,
                "user": UserProfileSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class CustomTokenObtainPairView(TokenObtainPairView):
    """JWT login endpoint returning access/refresh tokens plus serialized user."""

    serializer_class = CustomTokenObtainPairSerializer


class CustomTokenRefreshView(TokenRefreshView):
    """JWT refresh endpoint."""

    permission_classes = [AllowAny]


class LogoutView(APIView):
    """Blacklists the submitted refresh token on logout."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"detail": "Refresh token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
        except TokenError:
            return Response(
                {"detail": "Invalid or expired refresh token."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"detail": "Successfully logged out."}, status=status.HTTP_200_OK)


class MeView(generics.RetrieveUpdateAPIView):
    """Returns or updates the authenticated user's own account profile."""

    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class MyStudioView(generics.RetrieveUpdateAPIView):
    """
    Returns or updates ONLY the authenticated photographer's own studio.
    Never accepts a studio ID from URL/query params to enforce strict isolation.
    """

    serializer_class = PhotographerStudioSerializer
    permission_classes = [IsPhotographer]

    def get_object(self):
        return self.request.user.studio


class ChangePasswordView(APIView):
    """Allows an authenticated user to rotate their password."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password", "updated_at"])
        return Response({"detail": "Password updated successfully."})


class AdminRolePingView(APIView):
    """Protected endpoint verifying Super Admin RBAC enforcement."""

    permission_classes = [IsSuperAdmin]

    def get(self, request):
        return Response(
            {
                "status": "authorized",
                "role": request.user.role,
                "email": request.user.email,
            }
        )
