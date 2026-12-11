"""Django admin registration for User, PhotographerStudio, and CustomerProfile."""

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q

from accounts.models import (
    CustomerProfile,
    PhotographerStudio,
    StudioMembership,
    User,
    UserRole,
)
from subscriptions.usage import (
    SubscriptionLimitExceeded,
    check_photographer_membership_limit,
)


class AccountsUserCreationForm(forms.ModelForm):
    """Admin form for staff-created photographer accounts. Super admins use createsuperuser."""

    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Password confirmation", widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "phone", "role")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = [
            (UserRole.PHOTOGRAPHER, UserRole.PHOTOGRAPHER.label),
        ]
        self.fields["role"].initial = UserRole.PHOTOGRAPHER

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("The two password fields do not match.")
        if password2:
            validate_password(password2)
        return password2

    def clean_role(self):
        role = self.cleaned_data.get("role")
        if role == UserRole.SUPER_ADMIN:
            raise forms.ValidationError(
                "Create super admin accounts with createsuperuser."
            )
        return role

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user


class AccountsUserChangeForm(forms.ModelForm):
    password = ReadOnlyPasswordHashField(
        label="Password",
        help_text="Raw passwords are not stored. Use the change-password form to set a new one.",
    )

    class Meta:
        model = User
        fields = (
            "email",
            "username",
            "first_name",
            "last_name",
            "phone",
            "role",
            "is_active",
            "is_staff",
            "is_superuser",
            "is_verified",
            "groups",
            "user_permissions",
        )

    def clean_role(self):
        role = self.cleaned_data.get("role")
        if role not in UserRole.values and role != getattr(self.instance, "role", None):
            raise forms.ValidationError("Select a valid role.")
        return role

    def clean_password(self):
        return self.initial.get("password")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = AccountsUserChangeForm
    add_form = AccountsUserCreationForm
    list_display = (
        "username",
        "email",
        "full_name_display",
        "role",
        "phone",
        "is_active",
        "is_staff",
    )
    list_filter = ("role", "is_active", "is_staff", "is_superuser")
    search_fields = ("username", "email", "first_name", "last_name", "phone")
    ordering = ("-date_joined",)
    filter_horizontal = ("groups", "user_permissions")
    readonly_fields = ("date_joined", "last_login", "username")

    fieldsets = (
        (None, {"fields": ("email", "username", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "phone", "role")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "is_verified",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "phone",
                    "role",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    @admin.display(description="Full name")
    def full_name_display(self, obj):
        return obj.get_full_name()

    def get_readonly_fields(self, request, obj=None):
        readonly = list(self.readonly_fields)
        if not request.user.is_superuser:
            readonly.extend(
                ["role", "is_staff", "is_superuser", "groups", "user_permissions"]
            )
        return readonly

    def save_model(self, request, obj, form, change):
        if obj.role == UserRole.SUPER_ADMIN and not request.user.is_superuser:
            raise PermissionDenied("Only a super admin can assign the super admin role.")
        if obj.is_superuser and not request.user.is_superuser:
            raise PermissionDenied("Only a super admin can grant superuser status.")
        super().save_model(request, obj, form, change)


@admin.register(PhotographerStudio)
class PhotographerStudioAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "email",
        "phone",
        "is_active",
        "created_at",
        "active_member_count",
    )
    list_filter = ("is_active", "country")
    search_fields = ("name", "slug", "email", "phone", "owner__email")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _active_member_count=Count(
                "memberships",
                filter=Q(memberships__is_active=True),
                distinct=True,
            )
        )

    @admin.display(description="Active members", ordering="_active_member_count")
    def active_member_count(self, obj):
        return obj._active_member_count

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StudioMembership)
class StudioMembershipAdmin(admin.ModelAdmin):
    list_display = (
        "studio",
        "user",
        "member_role",
        "is_active",
        "joined_at",
    )
    list_filter = ("member_role", "is_active", "studio")
    search_fields = ("studio__name", "user__email", "user__username")
    readonly_fields = ("joined_at",)
    autocomplete_fields = ("studio", "user")
    actions = None

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        try:
            with transaction.atomic():
                check_photographer_membership_limit(
                    obj.studio,
                    obj.user,
                    obj.member_role,
                    obj.is_active,
                )
                super().save_model(request, obj, form, change)
        except SubscriptionLimitExceeded as exc:
            raise ValidationError(str(exc)) from exc


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "preferred_language", "marketing_opt_in", "created_at")
    search_fields = ("user__email", "user__username", "user__first_name", "user__last_name")
