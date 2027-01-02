from decimal import Decimal
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from company.models import BrazilianState, CompanyEmployee
from company.services import create_staff_invitation
from company.tests.factories import FakeData


class StaffInvitationAPITests(APITestCase):
    def setUp(self):
        self.fake = FakeData()
        self.company = self.fake.company()
        self.owner = self.fake.owner(self.company)
        self.service = self.fake.service(self.company)
        self.invitation_task = patch(
            "notifications.tasks.send_staff_invitation_email.delay"
        ).start()
        self.welcome_task = patch(
            "notifications.tasks.send_welcome_email.delay"
        ).start()
        self.addCleanup(patch.stopall)

    def create_url(self):
        return reverse(
            "company-staff-invitation-create",
            kwargs={"company_slug": self.company.slug},
        )

    def detail_url(self, token):
        return reverse("staff-invitation-detail", kwargs={"token": token})

    def accept_url(self, token):
        return reverse("staff-invitation-accept", kwargs={"token": token})

    @override_settings(DEBUG=True)
    @patch.dict(
        "os.environ",
        {"FRONTEND_URL": "http://localhost:3000", "RESEND_API_KEY": ""},
    )
    def test_owner_creates_staff_invitation(self):
        self.client.force_authenticate(user=self.owner)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.create_url(),
                {
                    "email": self.fake.email(),
                    "full_name": "Barbeiro API",
                    "service_ids": [str(self.service.id)],
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("token_digest", response.data)
        self.assertTrue(
            response.data["dev_invitation_url"].startswith(
                "http://localhost:3000/invitations/"
            )
        )
        self.invitation_task.assert_called_once()

    @override_settings(DEBUG=True)
    @patch.dict(
        "os.environ",
        {"FRONTEND_URL": "http://localhost:3000", "RESEND_API_KEY": "secret"},
    )
    def test_owner_create_invitation_hides_dev_url_when_email_provider_is_configured(
        self,
    ):
        self.client.force_authenticate(user=self.owner)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.create_url(),
                {
                    "email": self.fake.email(),
                    "service_ids": [str(self.service.id)],
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data["dev_invitation_url"])

    def test_non_owner_cannot_create_staff_invitation(self):
        self.client.force_authenticate(user=self.fake.user())

        response = self.client.post(
            self.create_url(),
            {"email": self.fake.email(), "service_ids": []},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_rejects_invalid_service_for_invitation(self):
        other_company = self.fake.company()
        other_service = self.fake.service(other_company)
        self.client.force_authenticate(user=self.owner)

        response = self.client.post(
            self.create_url(),
            {
                "email": self.fake.email(),
                "service_ids": [str(other_service.id)],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_public_detail_returns_invitation(self):
        invitation = create_staff_invitation(
            self.company,
            self.owner,
            {"email": self.fake.email(), "service_ids": [self.service.id]},
        )

        response = self.client.get(self.detail_url(invitation.raw_token))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], invitation.email)
        self.assertNotIn("token_digest", response.data)

    def test_accept_invitation_creates_new_barber(self):
        invitation = create_staff_invitation(
            self.company,
            self.owner,
            {"email": self.fake.email(), "service_ids": [self.service.id]},
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.accept_url(invitation.raw_token),
                {
                    "full_name": "Aceite Barbeiro",
                    "password": self.fake.password(),
                    "password_confirmation": self.fake.password(),
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["role"], User.Role.BARBER)
        self.welcome_task.assert_called_once()

    def test_existing_user_must_authenticate_to_accept(self):
        existing_user = self.fake.user(email=self.fake.email())
        invitation = create_staff_invitation(
            self.company,
            self.owner,
            {"email": existing_user.email, "service_ids": []},
        )

        response = self.client.post(
            self.accept_url(invitation.raw_token), {}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_invited_user_accepts_invitation(self):
        user = self.fake.user(email=self.fake.email())
        invitation = create_staff_invitation(
            self.company,
            self.owner,
            {"email": user.email, "service_ids": []},
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            self.accept_url(invitation.raw_token), {}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            CompanyEmployee.objects.filter(
                user=user,
                company=self.company,
                role=User.Role.BARBER,
                is_active=True,
            ).exists()
        )

    def test_authenticated_wrong_user_cannot_accept_invitation(self):
        invitation = create_staff_invitation(
            self.company,
            self.owner,
            {"email": self.fake.email(), "service_ids": []},
        )
        self.client.force_authenticate(user=self.fake.user())

        response = self.client.post(
            self.accept_url(invitation.raw_token), {}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class CompanyPublicShowcaseAPITests(APITestCase):
    def setUp(self):
        self.fake = FakeData()

    def list_url(self):
        return reverse("company-public-list")

    def detail_url(self, company_slug):
        return reverse(
            "company-public-detail",
            kwargs={"company_slug": company_slug},
        )

    def test_public_list_returns_only_active_companies_paginated_and_ordered(self):
        alpha = self.fake.company(
            name="Alpha Barber",
            slug="alpha-barber",
            description="Cortes classicos",
            whatsapp="5511999998888",
            zip_code="01310-100",
            address="Av. Paulista, 1000",
            neighborhood="Bela Vista",
            city="Sao Paulo",
            state=BrazilianState.SP,
            google_place_id="ChIJalpha123",
            google_maps_url="https://maps.app.goo.gl/alpha123",
            latitude=Decimal("-23.561414"),
            longitude=Decimal("-46.655881"),
        )
        beta = self.fake.company(name="Beta Barber", slug="beta-barber")
        self.fake.company(
            name="Inativa Barber",
            slug="inativa-barber",
            is_active=False,
        )
        self.fake.owner(alpha)

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        self.assertIsNone(response.data["next"])
        self.assertIsNone(response.data["previous"])
        results = response.data["results"]
        self.assertEqual([item["slug"] for item in results], [alpha.slug, beta.slug])

        first = results[0]
        self.assertEqual(first["zip_code"], "01310-100")
        self.assertEqual(first["whatsapp"], "5511999998888")
        self.assertEqual(first["state"], BrazilianState.SP)
        self.assertNotIn("google_place_id", first)
        self.assertNotIn("owner", first)
        self.assertNotIn("email", first)

    def test_public_list_pagination_default_custom_and_max_page_size(self):
        for index in range(15):
            self.fake.company(
                name=f"Barber {index:02d}",
                slug=f"barber-{index:02d}",
            )

        default_resp = self.client.get(self.list_url())
        self.assertEqual(default_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(default_resp.data["count"], 15)
        self.assertEqual(len(default_resp.data["results"]), 12)
        self.assertIsNotNone(default_resp.data["next"])

        custom_resp = self.client.get(self.list_url(), {"page_size": 5, "page": 2})
        self.assertEqual(custom_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(custom_resp.data["results"]), 5)
        self.assertEqual(custom_resp.data["results"][0]["slug"], "barber-05")

        capped_resp = self.client.get(self.list_url(), {"page_size": 100})
        self.assertEqual(capped_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(capped_resp.data["results"]), 15)

    def test_public_list_filters_by_search_state_and_city(self):
        sp_centro = self.fake.company(
            name="Fenix Centro",
            slug="fenix-centro",
            neighborhood="Republica",
            city="Sao Paulo",
            state=BrazilianState.SP,
        )
        sp_campinas = self.fake.company(
            name="Corte Real",
            slug="corte-real-cps",
            neighborhood="Cambui",
            city="Campinas",
            state=BrazilianState.SP,
        )
        self.fake.company(
            name="Carioca Club",
            slug="carioca-club",
            neighborhood="Copacabana",
            city="Rio de Janeiro",
            state=BrazilianState.RJ,
        )

        by_name = self.client.get(self.list_url(), {"search": "fenix"})
        self.assertEqual(
            [item["slug"] for item in by_name.data["results"]],
            [sp_centro.slug],
        )

        by_slug = self.client.get(self.list_url(), {"search": "real-cps"})
        self.assertEqual(
            [item["slug"] for item in by_slug.data["results"]],
            [sp_campinas.slug],
        )

        by_neighborhood = self.client.get(self.list_url(), {"search": "cambui"})
        self.assertEqual(
            [item["slug"] for item in by_neighborhood.data["results"]],
            [sp_campinas.slug],
        )

        by_state_and_city = self.client.get(
            self.list_url(),
            {"state": "sp", "city": "paulo"},
        )
        self.assertEqual(
            [item["slug"] for item in by_state_and_city.data["results"]],
            [sp_centro.slug],
        )

    def test_public_list_and_detail_compute_active_counts_without_cross_product(
        self,
    ):
        company = self.fake.company(
            name="Studio Contagem",
            slug="studio-contagem",
            google_place_id="ChIJcount123",
        )
        self.fake.owner(company)
        self.fake.service(company, is_active=True)
        self.fake.service(company, is_active=True)
        self.fake.service(company, is_active=False)
        self.fake.barber(company, is_active=True, user_is_active=True)
        self.fake.barber(company, is_active=True, user_is_active=True)
        self.fake.barber(company, is_active=False, user_is_active=True)
        self.fake.barber(company, is_active=True, user_is_active=False)

        list_resp = self.client.get(self.list_url())
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(list_resp.data["results"][0]["services_count"], 2)
        self.assertEqual(list_resp.data["results"][0]["barbers_count"], 2)

        detail_resp = self.client.get(self.detail_url(company.slug))
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_resp.data["services_count"], 2)
        self.assertEqual(detail_resp.data["barbers_count"], 2)
        self.assertEqual(detail_resp.data["google_place_id"], "ChIJcount123")

    def test_public_detail_returns_404_for_inactive_or_nonexistent_company(self):
        inactive = self.fake.company(slug="empresa-inativa", is_active=False)

        inactive_resp = self.client.get(self.detail_url(inactive.slug))
        missing_resp = self.client.get(self.detail_url("nao-existe"))

        self.assertEqual(inactive_resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(missing_resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_openapi_schema_documents_public_company_endpoints(self):
        response = self.client.get("/api/schema/", {"format": "json"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        paths = response.data["paths"]

        list_op = paths["/api/v1/companies/"]["get"]
        list_param_names = {param["name"] for param in list_op["parameters"]}
        self.assertTrue(
            {"search", "state", "city", "page", "page_size"}.issubset(
                list_param_names
            )
        )
        list_200_ref = list_op["responses"]["200"]["content"]["application/json"][
            "schema"
        ]["$ref"]
        self.assertEqual(
            list_200_ref,
            "#/components/schemas/PaginatedCompanyPublicListList",
        )

        detail_op = paths["/api/v1/companies/{company_slug}/"]["get"]
        self.assertIn("200", detail_op["responses"])
        self.assertIn("404", detail_op["responses"])
        detail_schema = response.data["components"]["schemas"][
            "CompanyPublicDetail"
        ]
        self.assertIn("google_place_id", detail_schema["properties"])
        self.assertIn("zip_code", detail_schema["properties"])
