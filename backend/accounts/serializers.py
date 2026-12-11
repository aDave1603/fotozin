"""Serializers for authentication, registration, user profiles, and studios."""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from accounts.models import (
    PhotographerStudio,
    UserRole,
    phone_validator,
)

User = get_user_model()


def split_person_name(name):
    parts = (name or "").strip().split()
    if not parts:
        raise serializers.ValidationError("Name is required.")
    first_name = parts[0][:150]
    last_name = " ".join(parts[1:])[:150]
    return first_name, last_name


class PhotographerStudioSerializer(serializers.ModelSerializer):
    """Serializer for the authenticated photographer's studio profile."""

    owner_email = serializers.EmailField(source="owner.email", read_only=True)
    studio_name = serializers.CharField(source="name")
    storage_used_mb = serializers.SerializerMethodField()

    class Meta:
        model = PhotographerStudio
        fields = [
            "id",
            "owner_email",
            "studio_name",
            "slug",
            "tagline",
            "bio",
            "website",
            "city",
            "country",
            "storage_quota_mb",
            "storage_used_bytes",
            "storage_used_mb",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "owner_email",
            "slug",
            "storage_quota_mb",
            "storage_used_bytes",
            "storage_used_mb",
            "is_active",
            "created_at",
            "updated_at",
        ]

    def get_storage_used_mb(self, obj):
        return round(obj.storage_used_bytes / (1024 * 1024), 2)


class UserProfileSerializer(serializers.ModelSerializer):
    """Read and update the signed-in user's own profile. Role is never writable."""

    full_name = serializers.CharField(read_only=True)
    studio = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "phone",
            "role",
            "is_active",
            "is_staff",
            "is_superuser",
            "is_verified",
            "date_joined",
            "created_at",
            "studio",
        ]
        read_only_fields = [
            "id",
            "username",
            "email",
            "full_name",
            "role",
            "is_active",
            "is_staff",
            "is_superuser",
            "is_verified",
            "date_joined",
            "created_at",
            "studio",
        ]

    def get_studio(self, obj):
        studio = obj.studio
        if studio is None:
            return None
        return PhotographerStudioSerializer(studio).data

    def validate(self, attrs):
        if "role" in getattr(self, "initial_data", {}):
            raise serializers.ValidationError(
                {"role": "You cannot change your role."}
            )
        return attrs

    def validate_phone(self, value):
        if value:
            phone_validator(value)
        return value


class PhotographerRegisterSerializer(serializers.Serializer):
    """Registers a photographer. Callers cannot choose super_admin."""

    name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    studio_name = serializers.CharField(
        max_length=160,
        required=False,
        allow_blank=True,
        default="",
    )
    city = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    country = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        requested_role = self.initial_data.get("role")
        if requested_role not in (None, "", UserRole.PHOTOGRAPHER):
            raise serializers.ValidationError(
                {"role": "Public registration cannot assign the super admin role."}
            )
        for flag in ("is_superuser", "is_staff"):
            raw = self.initial_data.get(flag)
            if str(raw).lower() in {"true", "1", "yes"}:
                raise serializers.ValidationError(
                    {flag: "Public registration cannot grant staff or superuser access."}
                )
        return attrs

    def validate_email(self, value):
        normalized = value.strip().lower()
        if User.objects.filter(email=normalized).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return normalized

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_phone(self, value):
        if value:
            phone_validator(value)
        return value

    def validate_name(self, value):
        first_name, last_name = split_person_name(value)
        self._split_name = (first_name, last_name)
        return value.strip()

    @transaction.atomic
    def create(self, validated_data):
        first_name, last_name = getattr(
            self,
            "_split_name",
            split_person_name(validated_data.get("name", "")),
        )
        password = validated_data.pop("password")
        validated_data.pop("name", None)
        studio_name = validated_data.pop("studio_name", "").strip()
        city = validated_data.pop("city", "")
        country = validated_data.pop("country", "")

        user = User.objects.create_user(
            password=password,
            first_name=first_name,
            last_name=last_name,
            role=UserRole.PHOTOGRAPHER,
            is_staff=False,
            is_superuser=False,
            **validated_data,
        )
        if studio_name:
            PhotographerStudio.objects.create(
                owner=user,
                name=studio_name,
                city=city,
                country=country,
            )
        return user


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Issues JWTs only to active Super Admin and Photographer accounts."""

    @classmethod
    def get_token(cls, user):
        if not user.is_active or user.role not in (
            UserRole.SUPER_ADMIN,
            UserRole.PHOTOGRAPHER,
        ):
            raise AuthenticationFailed(
                "No active account found with the given credentials."
            )

        token = super().get_token(user)
        token["email"] = user.email
        token["role"] = user.role
        token["full_name"] = user.get_full_name()
        studio = user.studio if user.role == UserRole.PHOTOGRAPHER else None
        if studio:
            token["studio_id"] = str(studio.id)
            token["studio_slug"] = studio.slug
        return token

    def validate(self, attrs):
        if "email" in attrs and isinstance(attrs["email"], str):
            attrs["email"] = attrs["email"].strip().lower()
        data = super().validate(attrs)
        if not self.user.is_active:
            raise AuthenticationFailed(
                "No active account found with the given credentials."
            )
        data["user"] = UserProfileSerializer(self.user).data
        return data


class ChangePasswordSerializer(serializers.Serializer):
    """Validates the current password and stores a new strong password hash."""

    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=8)

    def validate_current_password(self, value):
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value
