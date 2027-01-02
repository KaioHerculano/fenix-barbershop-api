from unittest.mock import patch

from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import CustomerProfile, User
from accounts.tests.factories import FakeData
from company.models import Company, CompanyEmployee


class AccountAPITests(APITestCase):
    def setUp(self):
        self.fake = FakeData()
        self.welcome_task = patch("accounts.services.send_welcome_email.delay").start()
        self.reset_task = patch(
            "accounts.services.send_password_reset_email.delay"
        ).start()
        self.addCleanup(patch.stopall)

    def test_owner_registration_creates_company_and_owner_link(self):
        payload = self.fake.owner_payload()
        url = reverse("owner_registration")

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, payload, format="json")

        user = User.objects.get(email=payload["email"])
        company = Company.objects.get(slug=payload["company_slug"])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            CompanyEmployee.objects.filter(
                user=user,
                company=company,
                role=User.Role.OWNER,
            ).exists()
        )

    def test_owner_registration_rejects_duplicate_email(self):
        user = self.fake.user()
        payload = self.fake.owner_payload()
        payload["email"] = user.email
        url = reverse("owner_registration")

        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_owner_registration_rejects_duplicate_company_slug(self):
        company = Company.objects.create(name="BarberFlow", slug="barberflow")
        payload = self.fake.owner_payload()
        payload["company_slug"] = company.slug
        url = reverse("owner_registration")

        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_customer_registration_creates_customer_profile(self):
        payload = self.fake.customer_payload()
        url = reverse("customer_registration")

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, payload, format="json")

        user = User.objects.get(email=payload["email"])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())
        self.welcome_task.assert_called_once_with(str(user.id))

    def test_customer_registration_rejects_password_mismatch(self):
        payload = self.fake.customer_payload()
        payload["password_confirmation"] = "DifferentPass123!"
        url = reverse("customer_registration")

        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")

    def test_user_me_requires_authentication(self):
        response = self.client.get(reverse("user_me"))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_user_me_returns_authenticated_user(self):
        user = self.fake.user(full_name="Cliente Logado")
        self.client.force_authenticate(user=user)

        response = self.client.get(reverse("user_me"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], user.email)
        self.assertEqual(response.data["memberships"], [])
        self.assertNotIn("password", response.data)

    def test_user_me_returns_only_active_memberships_of_active_companies(self):
        user = self.fake.user(full_name="Owner Multi")
        company_b = Company.objects.create(name="Zebra Barber", slug="zebra-barber")
        company_a = Company.objects.create(name="Alpha Barber", slug="alpha-barber")
        inactive_company = Company.objects.create(
            name="Inativa Barber",
            slug="inativa-barber",
            is_active=False,
        )
        company_inactive_link = Company.objects.create(
            name="Sem Vinculo",
            slug="sem-vinculo",
        )
        CompanyEmployee.objects.create(
            user=user,
            company=company_b,
            role=User.Role.BARBER,
            is_active=True,
        )
        CompanyEmployee.objects.create(
            user=user,
            company=company_a,
            role=User.Role.OWNER,
            is_active=True,
        )
        CompanyEmployee.objects.create(
            user=user,
            company=inactive_company,
            role=User.Role.OWNER,
            is_active=True,
        )
        CompanyEmployee.objects.create(
            user=user,
            company=company_inactive_link,
            role=User.Role.BARBER,
            is_active=False,
        )
        self.client.force_authenticate(user=user)

        response = self.client.get(reverse("user_me"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["memberships"],
            [
                {
                    "company_id": str(company_a.id),
                    "company_slug": "alpha-barber",
                    "company_name": "Alpha Barber",
                    "role": User.Role.OWNER,
                    "is_active": True,
                },
                {
                    "company_id": str(company_b.id),
                    "company_slug": "zebra-barber",
                    "company_name": "Zebra Barber",
                    "role": User.Role.BARBER,
                    "is_active": True,
                },
            ],
        )

    def test_user_me_updates_allowed_fields(self):
        user = self.fake.user()
        company = Company.objects.create(name="BarberFlow", slug="barberflow-me")
        CompanyEmployee.objects.create(
            user=user,
            company=company,
            role=User.Role.OWNER,
            is_active=True,
        )
        self.client.force_authenticate(user=user)

        response = self.client.patch(
            reverse("user_me"),
            {"full_name": "Nome Atualizado", "phone": "65988888888"},
            format="json",
        )

        user.refresh_from_db()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(user.full_name, "Nome Atualizado")
        self.assertEqual(user.phone, "65988888888")
        self.assertEqual(len(response.data["memberships"]), 1)
        self.assertEqual(
            response.data["memberships"][0]["company_slug"], "barberflow-me"
        )

    def test_user_me_rejects_invalid_payload_with_standard_error(self):
        user = self.fake.user()
        self.client.force_authenticate(user=user)

        response = self.client.patch(
            reverse("user_me"),
            {"full_name": ""},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")

    def test_password_reset_request_accepts_valid_email(self):
        user = self.fake.user()

        response = self.client.post(
            reverse("password_reset_request"),
            {"email": user.email},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.reset_task.assert_called_once()

    def test_password_reset_request_rejects_invalid_email(self):
        response = self.client.post(
            reverse("password_reset_request"),
            {"email": "invalid"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")

    def test_password_reset_confirm_updates_password(self):
        user = self.fake.user()
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)

        response = self.client.post(
            reverse("password_reset_confirm"),
            {
                "uidb64": uid,
                "token": token,
                "new_password": "NewStrong123!",
                "new_password_confirmation": "NewStrong123!",
            },
            format="json",
        )

        user.refresh_from_db()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(user.check_password("NewStrong123!"))

    def test_password_reset_confirm_rejects_invalid_token(self):
        user = self.fake.user()
        uid = urlsafe_base64_encode(force_bytes(user.pk))

        response = self.client.post(
            reverse("password_reset_confirm"),
            {
                "uidb64": uid,
                "token": "invalid-token",
                "new_password": "NewStrong123!",
                "new_password_confirmation": "NewStrong123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")

    def test_password_reset_confirm_rejects_password_mismatch(self):
        response = self.client.post(
            reverse("password_reset_confirm"),
            {
                "uidb64": "invalid",
                "token": "invalid",
                "new_password": "NewStrong123!",
                "new_password_confirmation": "OtherStrong123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")

    def test_login_returns_jwt_tokens_for_valid_credentials(self):
        user = self.fake.user()

        response = self.client.post(
            reverse("token_obtain_pair"),
            {"email": user.email, "password": self.fake.password()},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_login_rejects_invalid_credentials_with_standard_error(self):
        user = self.fake.user()

        response = self.client.post(
            reverse("token_obtain_pair"),
            {"email": user.email, "password": "WrongPassword123!"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("error", response.data)
        self.assertEqual(response.data["error"]["code"], "no_active_account")

    def test_login_rejects_inactive_user(self):
        user = self.fake.user()
        user.is_active = False
        user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("token_obtain_pair"),
            {"email": user.email, "password": self.fake.password()},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("error", response.data)

    def test_token_refresh_returns_new_access_token(self):
        user = self.fake.user()
        login_response = self.client.post(
            reverse("token_obtain_pair"),
            {"email": user.email, "password": self.fake.password()},
            format="json",
        )

        response = self.client.post(
            reverse("token_refresh"),
            {"refresh": login_response.data["refresh"]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_token_refresh_rejects_invalid_token_with_standard_error(self):
        response = self.client.post(
            reverse("token_refresh"),
            {"refresh": "invalid-refresh-token"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("error", response.data)
