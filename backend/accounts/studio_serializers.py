"""Serializers for multi-tenant studio and membership APIs."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from accounts.models import Studio, StudioMemberRole, StudioMembership, phone_validator

User = get_user_model()


class StudioSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(max_length=180, required=False)

    class Meta:
        model = Studio
        fields = [
            "id",
            "name",
            "slug",
            "email",
            "phone",
            "logo",
            "address",
            "website",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_slug(self, value):
        studios = Studio.objects.filter(slug=value)
        if self.instance:
            studios = studios.exclude(pk=self.instance.pk)
        if studios.exists():
            raise serializers.ValidationError("This slug is already in use.")
        return value

    def validate_phone(self, value):
        if value:
            phone_validator(value)
        return value


class StudioMembershipSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True),
        required=False,
    )
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)

    class Meta:
        model = StudioMembership
        fields = [
            "id",
            "user",
            "user_email",
            "user_name",
            "member_role",
            "joined_at",
            "is_active",
        ]
        read_only_fields = ["id", "user_email", "user_name", "joined_at"]

    def validate_user(self, user):
        if user.role != "photographer":
            raise serializers.ValidationError(
                "Only photographer accounts can be added as studio members."
            )
        studio = self.context["studio"]
        if StudioMembership.objects.filter(
            studio=studio,
            user=user,
            is_active=True,
        ).exists():
            raise serializers.ValidationError(
                "This user already has an active membership in the studio."
            )
        return user

    def validate(self, attrs):
        request = self.context["request"]
        role = attrs.get("member_role", getattr(self.instance, "member_role", None))
        if not self.instance and "user" not in attrs:
            raise serializers.ValidationError({"user": "A user is required."})
        if (
            role == StudioMemberRole.OWNER
            and not self.instance
            and attrs.get("user") == request.user
        ):
            raise serializers.ValidationError(
                {"user": "You cannot assign yourself an owner membership."}
            )
        return attrs
