"""Role-based access control and strict tenant-isolation permissions."""

from rest_framework.permissions import BasePermission

from accounts.models import StudioMemberRole, StudioMembership, UserRole


def is_super_admin(user):
    return bool(
        user
        and user.is_authenticated
        and (
            user.is_superuser
            or user.role == UserRole.SUPER_ADMIN
        )
    )


def accessible_studios(user):
    """Return only active studios the user may access; platform admins see all."""
    from accounts.models import Studio

    studios = Studio.objects.all()
    if is_super_admin(user):
        return studios
    return studios.filter(
        is_active=True,
        memberships__user=user,
        memberships__is_active=True,
    ).distinct()


def has_active_studio_membership(user, studio, roles=None):
    if is_super_admin(user):
        return True
    memberships = StudioMembership.objects.filter(
        user=user,
        studio=studio,
        is_active=True,
        studio__is_active=True,
    )
    if roles is not None:
        memberships = memberships.filter(member_role__in=roles)
    return memberships.exists()


def studio_for_object(obj):
    return getattr(obj, "studio", obj)


class IsSuperAdmin(BasePermission):
    """Allows access only to authenticated Super Admin users."""

    message = "Super Admin privileges are required."

    def has_permission(self, request, view):
        return is_super_admin(request.user)


class IsPhotographer(BasePermission):
    """Allows access only to authenticated Photographers with an active studio."""

    message = "Photographer account privileges are required."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.PHOTOGRAPHER
            and request.user.studio is not None
        )


class IsStudioOwner(BasePermission):
    """
    Object-level permission guaranteeing a photographer can only read or modify
    resources belonging to their own studio. Super Admins are explicitly granted
    only when views combine this with IsSuperAdmin; by default, strict owner check.
    """

    message = "You do not have permission to access another studio's resource."

    def has_object_permission(self, request, view, obj):
        if not (request.user and request.user.is_authenticated):
            return False

        studio = getattr(request.user, "studio", None)
        if studio is None or not studio.is_active:
            return False

        if hasattr(obj, "studio_id"):
            return obj.studio_id == studio.id
        if hasattr(obj, "owner_id"):
            return obj.owner_id == request.user.id
        return False


class IsStudioMember(BasePermission):
    """Object permission for any active member of an accessible studio."""

    message = "You are not an active member of this studio."

    def has_object_permission(self, request, view, obj):
        studio = studio_for_object(obj)
        return has_active_studio_membership(request.user, studio)


class CanManageStudio(BasePermission):
    """Object permission for active studio owners/managers and platform admins."""

    message = "Only studio owners or managers can manage this studio."

    def has_object_permission(self, request, view, obj):
        studio = studio_for_object(obj)
        return has_active_studio_membership(
            request.user,
            studio,
            roles=(StudioMemberRole.OWNER, StudioMemberRole.MANAGER),
        )
