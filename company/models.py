import uuid
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe

from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from django.db import models
from django.utils import timezone

from accounts.models import User
from company.validators import (
    normalize_whatsapp,
    normalize_zip_code,
    validate_coordinates_pair,
    validate_google_maps_url,
)


class BrazilianState(models.TextChoices):
    AC = "AC", "Acre"
    AL = "AL", "Alagoas"
    AP = "AP", "Amapá"
    AM = "AM", "Amazonas"
    BA = "BA", "Bahia"
    CE = "CE", "Ceará"
    DF = "DF", "Distrito Federal"
    ES = "ES", "Espírito Santo"
    GO = "GO", "Goiás"
    MA = "MA", "Maranhão"
    MT = "MT", "Mato Grosso"
    MS = "MS", "Mato Grosso do Sul"
    MG = "MG", "Minas Gerais"
    PA = "PA", "Pará"
    PB = "PB", "Paraíba"
    PR = "PR", "Paraná"
    PE = "PE", "Pernambuco"
    PI = "PI", "Piauí"
    RJ = "RJ", "Rio de Janeiro"
    RN = "RN", "Rio Grande do Norte"
    RS = "RS", "Rio Grande do Sul"
    RO = "RO", "Rondônia"
    RR = "RR", "Roraima"
    SC = "SC", "Santa Catarina"
    SP = "SP", "São Paulo"
    SE = "SE", "Sergipe"
    TO = "TO", "Tocantins"


class Company(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, max_length=100)
    description = models.TextField(
        max_length=500,
        validators=[MaxLengthValidator(500)],
        blank=True,
        default="",
    )
    whatsapp = models.CharField(max_length=20, blank=True, default="")
    zip_code = models.CharField(max_length=9, blank=True, default="")
    address = models.CharField(max_length=255, blank=True, default="")
    neighborhood = models.CharField(max_length=120, blank=True, default="")
    city = models.CharField(max_length=120, blank=True, default="", db_index=True)
    state = models.CharField(
        max_length=2,
        choices=BrazilianState.choices,
        blank=True,
        default="",
    )
    google_place_id = models.CharField(max_length=255, blank=True, default="")
    google_maps_url = models.URLField(max_length=500, blank=True, default="")
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Empresa"
        verbose_name_plural = "Empresas"
        indexes = [
            models.Index(fields=["state", "city"], name="company_state_city_idx"),
        ]

    def clean(self):
        errors = {}
        try:
            self.whatsapp = normalize_whatsapp(self.whatsapp)
        except ValidationError as exc:
            errors["whatsapp"] = exc.messages

        try:
            self.zip_code = normalize_zip_code(self.zip_code)
        except ValidationError as exc:
            errors["zip_code"] = exc.messages

        try:
            self.google_maps_url = validate_google_maps_url(self.google_maps_url)
        except ValidationError as exc:
            errors["google_maps_url"] = exc.messages

        try:
            validate_coordinates_pair(self.latitude, self.longitude)
        except ValidationError as exc:
            errors["latitude"] = exc.messages

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.name


class CompanyEmployee(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    company = models.ForeignKey(
        "company.Company",
        on_delete=models.CASCADE,
        related_name="employees",
    )
    role = models.CharField(max_length=20, choices=User.Role.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "company")

    def __str__(self):
        return f"{self.user.full_name} - {self.company.name}"


class StaffInvitation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(
        "company.Company",
        on_delete=models.CASCADE,
        related_name="staff_invitations",
    )
    email = models.EmailField()
    full_name = models.CharField(max_length=255, blank=True)
    role = models.CharField(
        max_length=20,
        choices=User.Role.choices,
        default=User.Role.BARBER,
    )
    services = models.ManyToManyField(
        "services.Service",
        blank=True,
        related_name="staff_invitations",
    )
    token_digest = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="sent_staff_invitations",
    )
    accepted_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        related_name="accepted_staff_invitations",
        blank=True,
        null=True,
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "email"], name="staff_invite_email_idx"),
            models.Index(fields=["token_digest"], name="staff_invite_token_idx"),
        ]

    @staticmethod
    def build_token():
        token = token_urlsafe(32)
        return token, StaffInvitation.digest_token(token)

    @staticmethod
    def digest_token(token):
        return sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def default_expiration():
        return timezone.now() + timedelta(days=7)

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def is_accepted(self):
        return self.accepted_at is not None

    def clean(self):
        if self.role != User.Role.BARBER:
            raise ValidationError({"role": "Convite deve ser para barbeiro."})

    def __str__(self):
        return f"{self.email} - {self.company.name}"
