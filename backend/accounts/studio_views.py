"""Tenant-scoped CRUD views for studios and their members."""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.models import (
    Studio,
    StudioMemberRole,
    StudioMembership,
    UserRole,
)
from accounts.studio_serializers import StudioMembershipSerializer, StudioSerializer
from subscriptions.usage import (
    SubscriptionLimitExceeded,
    check_photographer_membership_limit,
)
from common.permissions import (
    CanManageStudio,
    IsStudioMember,
    accessible_studios,
    has_active_studio_membership,
    is_super_admin,
)


class StudioListCreateView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = StudioSerializer

    def get(self, request):
        studios = accessible_studios(request.user)
        return Response(self.get_serializer(studios, many=True).data)

    @transaction.atomic
    def post(self, request):
        if request.user.role not in (UserRole.PHOTOGRAPHER, UserRole.SUPER_ADMIN) and not is_super_admin(request.user):
            raise PermissionDenied("Only photographers and Super Admins can create studios.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        studio = serializer.save(owner=request.user)
        return Response(
            self.get_serializer(studio).data,
            status=status.HTTP_201_CREATED,
        )


class StudioDetailView(GenericAPIView):
    serializer_class = StudioSerializer

    def get_permissions(self):
        permissions = [IsAuthenticated()]
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            permissions.append(CanManageStudio())
        else:
            permissions.append(IsStudioMember())
        return permissions

    def get_object(self):
        try:
            studio = accessible_studios(self.request.user).get(pk=self.kwargs["studio_id"])
        except Studio.DoesNotExist as exc:
            raise Http404 from exc
        self.check_object_permissions(self.request, studio)
        return studio

    def get(self, request, studio_id):
        return Response(self.get_serializer(self.get_object()).data)

    def put(self, request, studio_id):
        return self._update(request, partial=False)

    def patch(self, request, studio_id):
        return self._update(request, partial=True)

    def _update(self, request, partial):
        studio = self.get_object()
        serializer = self.get_serializer(studio, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, studio_id):
        studio = self.get_object()
        studio.is_active = False
        studio.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class StudioMembersView(GenericAPIView):
    serializer_class = StudioMembershipSerializer

    def get_permissions(self):
        permissions = [IsAuthenticated()]
        if self.request.method == "POST":
            permissions.append(CanManageStudio())
        else:
            permissions.append(IsStudioMember())
        return permissions

    def get_studio(self):
        try:
            studio = accessible_studios(self.request.user).get(pk=self.kwargs["studio_id"])
        except Studio.DoesNotExist as exc:
            raise Http404 from exc
        self.check_object_permissions(self.request, studio)
        return studio

    def get(self, request, studio_id):
        studio = self.get_studio()
        memberships = StudioMembership.objects.filter(studio=studio).select_related("user")
        return Response(
            self.get_serializer(
                memberships,
                many=True,
                context={"request": request, "studio": studio},
            ).data
        )

    @transaction.atomic
    def post(self, request, studio_id):
        studio = self.get_studio()
        serializer = self.get_serializer(
            data=request.data,
            context={"request": request, "studio": studio},
        )
        serializer.is_valid(raise_exception=True)
        if (
            serializer.validated_data["member_role"] == StudioMemberRole.OWNER
            and not is_super_admin(request.user)
            and not has_active_studio_membership(
                request.user,
                studio,
                roles=(StudioMemberRole.OWNER,),
            )
        ):
            raise PermissionDenied("Only an owner or Super Admin can assign the owner role.")
        try:
            check_photographer_membership_limit(
                studio,
                serializer.validated_data["user"],
                serializer.validated_data["member_role"],
            )
        except SubscriptionLimitExceeded as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            membership = serializer.save(studio=studio)
        except IntegrityError as exc:
            raise ValidationError(
                {"user": "This user already has an active membership in the studio."}
            ) from exc
        return Response(
            self.get_serializer(
                membership,
                context={"request": request, "studio": studio},
            ).data,
            status=status.HTTP_201_CREATED,
        )


class StudioMemberDetailView(GenericAPIView):
    serializer_class = StudioMembershipSerializer
    permission_classes = [IsAuthenticated, CanManageStudio]

    def get_objects(self):
        try:
            studio = accessible_studios(self.request.user).get(pk=self.kwargs["studio_id"])
        except Studio.DoesNotExist as exc:
            raise Http404 from exc
        self.check_object_permissions(self.request, studio)
        try:
            membership = StudioMembership.objects.select_related("user", "studio").get(
                pk=self.kwargs["member_id"],
                studio=studio,
            )
        except StudioMembership.DoesNotExist as exc:
            raise Http404 from exc
        return studio, membership

    @transaction.atomic
    def patch(self, request, studio_id, member_id):
        studio, membership = self.get_objects()
        serializer = self.get_serializer(
            membership,
            data=request.data,
            partial=True,
            context={"request": request, "studio": studio},
        )
        serializer.is_valid(raise_exception=True)
        if (
            serializer.validated_data.get("member_role") == StudioMemberRole.OWNER
            and not is_super_admin(request.user)
            and not has_active_studio_membership(
                request.user,
                studio,
                roles=(StudioMemberRole.OWNER,),
            )
        ):
            raise PermissionDenied("Only an owner or Super Admin can assign the owner role.")
        if (
            membership.member_role == StudioMemberRole.OWNER
            and not is_super_admin(request.user)
            and not has_active_studio_membership(
                request.user,
                studio,
                roles=(StudioMemberRole.OWNER,),
            )
        ):
            raise PermissionDenied("Only an owner or Super Admin can manage an owner membership.")
        try:
            check_photographer_membership_limit(
                studio,
                membership.user,
                serializer.validated_data.get(
                    "member_role",
                    membership.member_role,
                ),
                serializer.validated_data.get("is_active", membership.is_active),
            )
        except SubscriptionLimitExceeded as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            serializer.save()
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages}) from exc
        except IntegrityError as exc:
            raise ValidationError(
                {"detail": "This user already has an active membership in the studio."}
            ) from exc
        return Response(serializer.data)

    def delete(self, request, studio_id, member_id):
        studio, membership = self.get_objects()
        if (
            membership.member_role == StudioMemberRole.OWNER
            and not is_super_admin(request.user)
            and not has_active_studio_membership(
                request.user,
                studio,
                roles=(StudioMemberRole.OWNER,),
            )
        ):
            raise PermissionDenied("Only an owner or Super Admin can manage an owner membership.")
        try:
            membership.is_active = False
            membership.save(update_fields=["is_active"])
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages}) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)
