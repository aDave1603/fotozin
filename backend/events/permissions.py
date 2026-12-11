"""Reusable event query scoping and studio-role permissions."""

from rest_framework.permissions import BasePermission

from accounts.models import StudioMemberRole, StudioMembership
from common.permissions import is_super_admin

EVENT_EDIT_ROLES = (
    StudioMemberRole.OWNER,
    StudioMemberRole.MANAGER,
    StudioMemberRole.PHOTOGRAPHER,
    StudioMemberRole.EDITOR,
)
EVENT_MANAGEMENT_ROLES = (
    StudioMemberRole.OWNER,
    StudioMemberRole.MANAGER,
    StudioMemberRole.PHOTOGRAPHER,
)


def accessible_events(user):
    """Scope event querysets to active memberships; platform admins see all."""
    from events.models import Event

    events = Event.objects.select_related("studio", "created_by").prefetch_related("settings")
    if is_super_admin(user):
        return events
    return events.filter(
        studio__is_active=True,
        studio__memberships__user=user,
        studio__memberships__is_active=True,
    ).distinct()


def has_studio_role(user, studio, roles=None):
    if is_super_admin(user):
        return True
    memberships = StudioMembership.objects.filter(
        user=user,
        studio=studio,
        studio__is_active=True,
        is_active=True,
    )
    if roles is not None:
        memberships = memberships.filter(member_role__in=roles)
    return memberships.exists()


def has_event_role(user, event, roles=None):
    return has_studio_role(user, event.studio, roles)


class IsEventMember(BasePermission):
    message = "You are not an active member of this event's studio."

    def has_object_permission(self, request, view, obj):
        return has_event_role(request.user, obj)


class CanEditEvent(BasePermission):
    message = "You do not have permission to edit this event."

    def has_object_permission(self, request, view, obj):
        return has_event_role(request.user, obj, EVENT_EDIT_ROLES)


class CanManageEvent(BasePermission):
    message = "Only owners, managers, and photographers can manage event status."

    def has_object_permission(self, request, view, obj):
        return has_event_role(request.user, obj, EVENT_MANAGEMENT_ROLES)


class CanManageEventSettings(BasePermission):
    message = "Only owners, managers, and photographers can update event settings."

    def has_object_permission(self, request, view, obj):
        return has_event_role(request.user, obj, EVENT_MANAGEMENT_ROLES)
