from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import (
    PhotographerStudio,
    StudioMemberRole,
    StudioMembership,
    UserRole,
)
from subscriptions.models import SubscriptionPlan

User = get_user_model()


class StudioAPITests(APITestCase):
    def setUp(self):
        SubscriptionPlan.objects.filter(slug="free").update(max_photographers=None)
        self.owner = self.create_user("owner@example.com")
        self.other_owner = self.create_user("other@example.com")
        self.member = self.create_user("member@example.com")
        self.manager = self.create_user("manager@example.com")
        self.owner_studio = self.create_studio(self.owner, "Owner Studio")
        self.other_studio = self.create_studio(self.other_owner, "Other Studio")
        StudioMembership.objects.create(
            studio=self.owner_studio,
            user=self.member,
            member_role=StudioMemberRole.PHOTOGRAPHER,
        )
        self.member_detail_url = reverse(
            "studios:studio-detail",
            args=[self.owner_studio.pk],
        )
        self.list_url = reverse("studios:studio-list")

    def create_user(self, email, role=UserRole.PHOTOGRAPHER):
        return User.objects.create_user(
            email=email,
            password="SecurePass!234",
            first_name=email.split("@")[0],
            role=role,
        )

    def create_studio(self, owner, name):
        return PhotographerStudio.objects.create(owner=owner, name=name)

    def add_member(self, studio, actor, user, role=StudioMemberRole.PHOTOGRAPHER):
        self.client.force_authenticate(actor)
        return self.client.post(
            reverse("studios:studio-members", args=[studio.pk]),
            {"user": str(user.pk), "member_role": role},
            format="json",
        )

    def test_photographer_creates_studio_and_owner_membership_atomically(self):
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            self.list_url,
            {
                "name": "Moments Photography",
                "email": "moments@example.com",
                "phone": "+1 555 0100",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        studio = PhotographerStudio.objects.get(pk=response.data["id"])
        self.assertEqual(studio.slug, "moments-photography")
        self.assertTrue(
            StudioMembership.objects.filter(
                studio=studio,
                user=self.manager,
                member_role=StudioMemberRole.OWNER,
                is_active=True,
            ).exists()
        )

    def test_slug_contact_validation_and_duplicate_slug(self):
        self.client.force_authenticate(self.manager)
        duplicate = self.client.post(
            self.list_url,
            {"name": "Duplicate", "slug": self.owner_studio.slug},
            format="json",
        )
        invalid_email = self.client.post(
            self.list_url,
            {"name": "Bad Email", "email": "not-an-email"},
            format="json",
        )
        invalid_phone = self.client.post(
            self.list_url,
            {"name": "Bad Phone", "phone": "call me"},
            format="json",
        )

        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("slug", duplicate.data)
        self.assertEqual(invalid_email.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(invalid_phone.status_code, status.HTTP_400_BAD_REQUEST)

    def test_photographer_lists_only_accessible_studios(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in response.data], [str(self.owner_studio.pk)])

    def test_active_member_can_access_authorized_studio(self):
        self.client.force_authenticate(self.member)
        response = self.client.get(self.member_detail_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Owner Studio")

    def test_unrelated_photographer_cannot_access_another_studio(self):
        self.client.force_authenticate(self.other_owner)
        response = self.client.get(self.member_detail_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_inactive_member_cannot_list_or_access_studio(self):
        StudioMembership.objects.filter(
            studio=self.owner_studio,
            user=self.member,
        ).update(is_active=False)
        self.client.force_authenticate(self.member)

        detail = self.client.get(self.member_detail_url)
        listing = self.client.get(self.list_url)

        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data, [])

    def test_owner_and_manager_can_add_members_but_photographer_cannot(self):
        StudioMembership.objects.create(
            studio=self.owner_studio,
            user=self.manager,
            member_role=StudioMemberRole.MANAGER,
        )
        new_member = self.create_user("new-member@example.com")

        denied = self.add_member(self.owner_studio, self.member, new_member)
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        added = self.add_member(
            self.owner_studio,
            self.manager,
            new_member,
            StudioMemberRole.EDITOR,
        )
        self.assertEqual(added.status_code, status.HTTP_201_CREATED)
        self.assertEqual(added.data["member_role"], StudioMemberRole.EDITOR)

    def test_unauthorized_user_cannot_assign_owner_role(self):
        StudioMembership.objects.create(
            studio=self.owner_studio,
            user=self.manager,
            member_role=StudioMemberRole.MANAGER,
        )
        target = self.create_user("target@example.com")
        response = self.add_member(
            self.owner_studio,
            self.manager,
            target,
            StudioMemberRole.OWNER,
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            StudioMembership.objects.filter(
                studio=self.owner_studio,
                user=target,
                is_active=True,
            ).exists()
        )

    def test_manager_cannot_assign_owner_role_through_direct_patch(self):
        manager_membership = StudioMembership.objects.create(
            studio=self.owner_studio,
            user=self.manager,
            member_role=StudioMemberRole.MANAGER,
        )
        target = self.create_user("direct-owner-target@example.com")
        target_membership = StudioMembership.objects.create(
            studio=self.owner_studio,
            user=target,
            member_role=StudioMemberRole.EDITOR,
        )
        SubscriptionPlan.objects.filter(slug="free").update(max_photographers=1)
        self.client.force_authenticate(self.manager)

        response = self.client.patch(
            reverse(
                "studios:studio-member-detail",
                args=[self.owner_studio.pk, target_membership.pk],
            ),
            {"member_role": StudioMemberRole.OWNER},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        target_membership.refresh_from_db()
        self.assertEqual(target_membership.member_role, StudioMemberRole.EDITOR)
        self.assertTrue(manager_membership.is_active)

    def test_owner_can_assign_owner_role_to_another_user(self):
        target = self.create_user("new-owner@example.com")
        response = self.add_member(
            self.owner_studio,
            self.owner,
            target,
            StudioMemberRole.OWNER,
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["member_role"], StudioMemberRole.OWNER)

    def test_active_membership_duplicate_is_prevented_by_api_and_database(self):
        response = self.add_member(self.owner_studio, self.owner, self.member)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StudioMembership.objects.create(
                    studio=self.owner_studio,
                    user=self.member,
                    member_role=StudioMemberRole.EDITOR,
                )

    def test_studio_deactivation_is_soft_and_removes_member_access(self):
        self.client.force_authenticate(self.owner)
        response = self.client.delete(self.member_detail_url)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.owner_studio.refresh_from_db()
        self.assertFalse(self.owner_studio.is_active)
        self.assertTrue(PhotographerStudio.objects.filter(pk=self.owner_studio.pk).exists())
        self.client.force_authenticate(self.member)
        self.assertEqual(
            self.client.get(self.member_detail_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_super_admin_can_list_and_access_all_studios(self):
        admin = self.create_user("admin@example.com", role=UserRole.SUPER_ADMIN)
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        self.client.force_authenticate(admin)

        listing = self.client.get(self.list_url)
        detail = self.client.get(self.member_detail_url)

        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listing.data), 2)
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

    def test_last_active_owner_cannot_be_removed(self):
        self.client.force_authenticate(self.owner)
        member_id = StudioMembership.objects.get(
            studio=self.owner_studio,
            user=self.owner,
        ).pk
        response = self.client.patch(
            reverse(
                "studios:studio-member-detail",
                args=[self.owner_studio.pk, member_id],
            ),
            {"is_active": False},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(
            StudioMembership.objects.get(pk=member_id).is_active
        )

    def test_direct_membership_api_calls_cannot_bypass_role_permissions(self):
        target = self.create_user("direct-target@example.com")
        member_id = StudioMembership.objects.create(
            studio=self.owner_studio,
            user=target,
            member_role=StudioMemberRole.PHOTOGRAPHER,
        ).pk
        self.client.force_authenticate(self.member)
        response = self.client.patch(
            reverse(
                "studios:studio-member-detail",
                args=[self.owner_studio.pk, member_id],
            ),
            {"member_role": StudioMemberRole.MANAGER},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            StudioMembership.objects.get(pk=member_id).member_role,
            StudioMemberRole.PHOTOGRAPHER,
        )
