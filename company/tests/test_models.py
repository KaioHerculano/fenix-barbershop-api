from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from company.models import BrazilianState, Company, StaffInvitation
from company.validators import (
    normalize_whatsapp,
    normalize_zip_code,
    validate_coordinates_pair,
    validate_google_maps_url,
)


class StaffInvitationModelTests(TestCase):
    def test_generates_token_and_digest(self):
        token, digest = StaffInvitation.build_token()

        self.assertNotEqual(token, digest)
        self.assertEqual(StaffInvitation.digest_token(token), digest)
        self.assertEqual(len(digest), 64)


class CompanyModelValidationTests(TestCase):
    def test_brazilian_state_contains_all_27_ufs(self):
        self.assertEqual(len(BrazilianState.values), 27)
        self.assertIn("SP", BrazilianState.values)
        self.assertIn("MT", BrazilianState.values)

    def test_normalize_whatsapp_accepts_masked_and_prepends_country_code(self):
        self.assertEqual(normalize_whatsapp(""), "")
        self.assertEqual(normalize_whatsapp("(11) 99999-8888"), "5511999998888")
        self.assertEqual(normalize_whatsapp("(65) 3333-4444"), "556533334444")
        self.assertEqual(normalize_whatsapp("+55 11 99999-8888"), "5511999998888")

    def test_normalize_whatsapp_rejects_invalid_values(self):
        for invalid in ("12345", "1199999888899", "4411999998888"):
            with self.assertRaises(ValidationError):
                normalize_whatsapp(invalid)

    def test_normalize_zip_code(self):
        self.assertEqual(normalize_zip_code(""), "")
        self.assertEqual(normalize_zip_code("01310100"), "01310-100")
        self.assertEqual(normalize_zip_code("01310-100"), "01310-100")
        with self.assertRaises(ValidationError):
            normalize_zip_code("1234")

    def test_validate_google_maps_url_accepts_only_official_https_hosts(self):
        valid_urls = [
            "",
            "https://maps.app.goo.gl/AbCdEf123",
            "https://goo.gl/maps/AbCdEf123",
            "https://maps.google.com/?q=BarberFlow",
            "https://maps.google.com.br/?q=BarberFlow",
            "https://www.google.com/maps/place/BarberFlow",
            "https://google.com.br/maps/search/?api=1&query=BarberFlow",
        ]
        for url in valid_urls:
            self.assertEqual(validate_google_maps_url(url), url)

        invalid_urls = [
            "http://maps.app.goo.gl/AbCdEf123",
            "https://evil.com/maps/place/Fake",
            "https://www.google.com/search?q=barbershop",
            "https://goo.gl/other/123",
            "https://maps.app.goo.gl/",
        ]
        for url in invalid_urls:
            with self.assertRaises(ValidationError):
                validate_google_maps_url(url)

    def test_validate_coordinates_pair_and_bounds(self):
        validate_coordinates_pair(None, None)
        validate_coordinates_pair(Decimal("-23.561414"), Decimal("-46.655881"))

        with self.assertRaises(ValidationError):
            validate_coordinates_pair(Decimal("-23.561414"), None)
        with self.assertRaises(ValidationError):
            validate_coordinates_pair(None, Decimal("-46.655881"))
        with self.assertRaises(ValidationError):
            validate_coordinates_pair(Decimal("91.0"), Decimal("0.0"))
        with self.assertRaises(ValidationError):
            validate_coordinates_pair(Decimal("0.0"), Decimal("-181.0"))

    def test_company_clean_normalizes_and_validates_fields(self):
        company = Company(
            name="BarberFlow Centro",
            slug="barberflow-centro",
            whatsapp="(11) 99999-8888",
            zip_code="01310100",
            city="São Paulo",
            state=BrazilianState.SP,
            google_maps_url="https://maps.app.goo.gl/AbCdEf123",
            latitude=Decimal("-23.561414"),
            longitude=Decimal("-46.655881"),
        )
        company.full_clean()
        self.assertEqual(company.whatsapp, "5511999998888")
        self.assertEqual(company.zip_code, "01310-100")

        invalid_company = Company(
            name="Inválida",
            slug="invalida",
            description="a" * 501,
            whatsapp="123",
            zip_code="123",
            google_maps_url="http://evil.com/fake",
            latitude=Decimal("-23.561414"),
        )
        with self.assertRaises(ValidationError) as ctx:
            invalid_company.full_clean()
        self.assertIn("description", ctx.exception.message_dict)
        self.assertIn("whatsapp", ctx.exception.message_dict)
        self.assertIn("zip_code", ctx.exception.message_dict)
        self.assertIn("google_maps_url", ctx.exception.message_dict)
        self.assertIn("latitude", ctx.exception.message_dict)
