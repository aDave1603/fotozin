"""Tests for photographer registration, JWT auth, profile updates, and role limits."""

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import PhotographerStudio, UserRole
from events.models import Event

User = get_user_model()


class AuthenticationAndIsolationTests(APITestCase):
    def setUp(self):
        self.health_url = reverse("health-check")
        self.register_url = reverse("accounts:register")
        self.login_url = reverse("accounts:login")
        self.refresh_url = reverse("accounts:token-refresh")
        self.logout_url = reverse("accounts:logout")
        self.profile_url = reverse("accounts:profile")
        self.password_url = reverse("accounts:change-password")
        self.studio_url = reverse("accounts:my-studio")
        self.admin_check_url = reverse("accounts:admin-check")

    def register_photographer(self, **overrides):
        payload = {
            "name": "Alice Lens",
            "email": "studioa@example.com",
            "password": "StrongPassword!123",
            "phone": "+1 555 0100",
            "studio_name": "Aurora Photography",
            "city": "Austin",
            "country": "USA",
        }
        payload.update(overrides)
        return self.client.post(self.register_url, payload, format="json")

    def test_health_check(self):
        response = self.client.get(self.health_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "ok")

    def test_photographer_registration(self):
        response = self.register_photographer(email="StudioA@Example.com")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        user_data = response.data["user"]
        self.assertEqual(user_data["email"], "studioa@example.com")
        self.assertEqual(user_data["first_name"], "Alice")
        self.assertEqual(user_data["last_name"], "Lens")
        self.assertEqual(user_data["phone"], "+1 555 0100")
        self.assertEqual(user_data["role"], UserRole.PHOTOGRAPHER)
        self.assertFalse(user_data["is_staff"])
        self.assertFalse(user_data["is_superuser"])
        self.assertTrue(user_data["username"])
        self.assertEqual(user_data["studio"]["studio_name"], "Aurora Photography")

        user = User.objects.get(email="studioa@example.com")
        self.assertNotEqual(user.password, "StrongPassword!123")
        self.assertTrue(user.check_password("StrongPassword!123"))
        self.assertTrue(user.password.startswith("pbkdf2_"))
        self.assertIsNotNone(user.date_joined)

    def test_duplicate_email_is_rejected(self):
        first = self.register_photographer()
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        duplicate = self.register_photographer(email="STUDIOA@example.com", name="Someone Else")
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", duplicate.data)
        self.assertEqual(User.objects.filter(email="studioa@example.com").count(), 1)

    def test_weak_password_is_rejected(self):
        response = self.register_photographer(password="12345678", email="weak@example.com")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)
        self.assertFalse(User.objects.filter(email="weak@example.com").exists())

    def test_public_super_admin_registration_is_rejected(self):
        response = self.register_photographer(
            email="attacker@example.com",
            role="super_admin",
            is_superuser=True,
            is_staff=True,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("role", response.data)
        self.assertFalse(User.objects.filter(email="attacker@example.com").exists())

        legacy_customer_path = self.client.post(
            "/api/accounts/register/customer/",
            {
                "name": "Bob Guest",
                "email": "guest@example.com",
                "password": "StrongPassword!123",
            },
            format="json",
        )
        self.assertEqual(legacy_customer_path.status_code, status.HTTP_404_NOT_FOUND)

    def test_login_with_correct_and_incorrect_credentials(self):
        self.register_photographer()
        success = self.client.post(
            self.login_url,
            {"email": "StudioA@Example.com", "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(success.status_code, status.HTTP_200_OK)
        self.assertIn("access", success.data)
        self.assertIn("refresh", success.data)
        self.assertEqual(success.data["user"]["email"], "studioa@example.com")
        self.assertEqual(success.data["user"]["role"], UserRole.PHOTOGRAPHER)
        AccessToken(success.data["access"])

        failure = self.client.post(
            self.login_url,
            {"email": "studioa@example.com", "password": "WrongPassword!123"},
            format="json",
        )
        self.assertEqual(failure.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_inactive_account_cannot_login_or_refresh(self):
        self.register_photographer()
        user = User.objects.get(email="studioa@example.com")
        refresh = RefreshToken.for_user(user)
        user.is_active = False
        user.save(update_fields=["is_active"])

        login_response = self.client.post(
            self.login_url,
            {"email": user.email, "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(login_response.status_code, status.HTTP_401_UNAUTHORIZED)

        refresh_response = self.client.post(
            self.refresh_url,
            {"refresh": str(refresh)},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_access_token_validation_and_refresh(self):
        registered = self.register_photographer()
        access = registered.data["access"]
        refresh = registered.data["refresh"]

        anonymous = self.client.get(self.profile_url)
        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")
        invalid = self.client.get(self.profile_url)
        self.assertEqual(invalid.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        profile = self.client.get(self.profile_url)
        self.assertEqual(profile.status_code, status.HTTP_200_OK)
        self.assertEqual(profile.data["email"], "studioa@example.com")

        refreshed = self.client.post(self.refresh_url, {"refresh": refresh}, format="json")
        self.assertEqual(refreshed.status_code, status.HTTP_200_OK)
        self.assertIn("access", refreshed.data)
        self.assertIn("refresh", refreshed.data)
        self.assertNotEqual(refreshed.data["refresh"], refresh)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}")
        profile_after_refresh = self.client.get(self.profile_url)
        self.assertEqual(profile_after_refresh.status_code, status.HTTP_200_OK)

        reused = self.client.post(self.refresh_url, {"refresh": refresh}, format="json")
        self.assertEqual(reused.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_profile_update_and_password_change(self):
        registered = self.register_photographer()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {registered.data['access']}")

        updated = self.client.patch(
            self.profile_url,
            {"first_name": "Alicia", "phone": "+44 7700 900123"},
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data["first_name"], "Alicia")
        self.assertEqual(updated.data["last_name"], "Lens")
        self.assertEqual(updated.data["phone"], "+44 7700 900123")
        self.assertEqual(updated.data["role"], UserRole.PHOTOGRAPHER)

        replaced = self.client.put(
            self.profile_url,
            {"first_name": "Alice", "last_name": "Lens", "phone": "+1 555 0199"},
            format="json",
        )
        self.assertEqual(replaced.status_code, status.HTTP_200_OK)
        self.assertEqual(replaced.data["phone"], "+1 555 0199")

        changed = self.client.post(
            self.password_url,
            {
                "current_password": "StrongPassword!123",
                "new_password": "EvenStronger!456",
            },
            format="json",
        )
        self.assertEqual(changed.status_code, status.HTTP_200_OK)
        user = User.objects.get(email="studioa@example.com")
        self.assertTrue(user.check_password("EvenStronger!456"))
        self.assertFalse(user.check_password("StrongPassword!123"))

        self.client.credentials()
        old_login = self.client.post(
            self.login_url,
            {"email": "studioa@example.com", "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(old_login.status_code, status.HTTP_401_UNAUTHORIZED)
        new_login = self.client.post(
            self.login_url,
            {"email": "studioa@example.com", "password": "EvenStronger!456"},
            format="json",
        )
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)

    def test_photographer_cannot_change_role_or_open_admin_api(self):
        registered = self.register_photographer()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {registered.data['access']}")

        role_change = self.client.patch(
            self.profile_url,
            {"role": UserRole.SUPER_ADMIN, "phone": "+1 555 0101"},
            format="json",
        )
        self.assertEqual(role_change.status_code, status.HTTP_400_BAD_REQUEST)
        user = User.objects.get(email="studioa@example.com")
        self.assertEqual(user.role, UserRole.PHOTOGRAPHER)
        self.assertEqual(user.phone, "+1 555 0100")

        admin_ping = self.client.get(self.admin_check_url)
        self.assertEqual(admin_ping.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_access_and_logout_blacklisting(self):
        User.objects.create_superuser(
            email="admin@fotozin.local",
            password="AdminPassword!123",
            first_name="Platform",
            last_name="Admin",
        )
        login_resp = self.client.post(
            self.login_url,
            {"email": "admin@fotozin.local", "password": "AdminPassword!123"},
            format="json",
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(login_resp.data["user"]["role"], UserRole.SUPER_ADMIN)
        self.assertTrue(login_resp.data["user"]["is_staff"])
        self.assertTrue(login_resp.data["user"]["is_superuser"])
        access = login_resp.data["access"]
        refresh = login_resp.data["refresh"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        admin_ping = self.client.get(self.admin_check_url)
        self.assertEqual(admin_ping.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_ping.data["role"], UserRole.SUPER_ADMIN)

        logout_resp = self.client.post(self.logout_url, {"refresh": refresh}, format="json")
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)

        refresh_resp = self.client.post(self.refresh_url, {"refresh": refresh}, format="json")
        self.assertEqual(refresh_resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_legacy_customer_cannot_authenticate(self):
        legacy_customer = User.objects.create_user(
            email="legacy-customer@example.com",
            password="StrongPassword!123",
            first_name="Legacy",
            last_name="Customer",
            role="CUSTOMER",
        )
        login_response = self.client.post(
            self.login_url,
            {"email": legacy_customer.email, "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(login_response.status_code, status.HTTP_401_UNAUTHORIZED)

        refresh = RefreshToken.for_user(legacy_customer)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
        me_response = self.client.get(self.profile_url)
        self.assertEqual(me_response.status_code, status.HTTP_200_OK)

        legacy_customer.is_active = False
        legacy_customer.save(update_fields=["is_active"])
        inactive_profile = self.client.get(self.profile_url)
        self.assertEqual(inactive_profile.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_strict_photographer_data_isolation(self):
        resp_a = self.register_photographer(
            email="photog_a@example.com",
            name="Photog A",
            studio_name="Studio Alpha",
        )
        resp_b = self.register_photographer(
            email="photog_b@example.com",
            name="Photog B",
            studio_name="Studio Beta",
        )
        self.assertEqual(resp_a.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_b.status_code, status.HTTP_201_CREATED)

        studio_a = PhotographerStudio.objects.get(owner__email="photog_a@example.com")
        studio_b = PhotographerStudio.objects.get(owner__email="photog_b@example.com")

        Event.objects.create(studio=studio_a, title="Alpha Wedding", slug="alpha-wedding")
        Event.objects.create(studio=studio_b, title="Beta Gala", slug="beta-gala")

        self.assertEqual(Event.objects.for_studio(studio_a).count(), 1)
        self.assertEqual(Event.objects.for_studio(studio_a).first().title, "Alpha Wedding")
        self.assertEqual(Event.objects.for_studio(studio_b).count(), 1)
        self.assertEqual(Event.objects.for_studio(studio_b).first().title, "Beta Gala")

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp_a.data['access']}")
        get_a = self.client.get(self.studio_url)
        self.assertEqual(get_a.status_code, status.HTTP_200_OK)
        self.assertEqual(get_a.data["studio_name"], "Studio Alpha")

        patch_a = self.client.patch(
            self.studio_url,
            {"id": str(studio_b.id), "tagline": "Updated Alpha"},
            format="json",
        )
        self.assertEqual(patch_a.status_code, status.HTTP_200_OK)
        studio_b.refresh_from_db()
        self.assertEqual(studio_b.tagline, "")
