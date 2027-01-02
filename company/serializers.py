import os

from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from company.models import Company, StaffInvitation
from notifications.emails import frontend_url
from services.models import Service


class StaffInvitationCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    service_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=True,
    )

    def validate_service_ids(self, value):
        company = self.context["company"]
        found = set(
            Service.objects.filter(
                id__in=value,
                company=company,
                is_active=True,
            ).values_list("id", flat=True)
        )
        missing = [service_id for service_id in value if service_id not in found]
        if missing:
            raise serializers.ValidationError("Servico invalido para esta empresa.")
        return value


class StaffInvitationSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    services = serializers.SerializerMethodField()
    is_expired = serializers.BooleanField(read_only=True)
    is_accepted = serializers.BooleanField(read_only=True)
    dev_invitation_url = serializers.SerializerMethodField()

    class Meta:
        model = StaffInvitation
        fields = [
            "id",
            "company_name",
            "email",
            "full_name",
            "role",
            "services",
            "expires_at",
            "is_expired",
            "is_accepted",
            "accepted_at",
            "created_at",
            "dev_invitation_url",
        ]

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_services(self, obj):
        return [
            {"id": service.id, "name": service.name} for service in obj.services.all()
        ]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_dev_invitation_url(self, obj):
        token = getattr(obj, "raw_token", None)
        if not settings.DEBUG or os.getenv("RESEND_API_KEY") or not token:
            return None
        return frontend_url(f"/invitations/{token}")


class StaffInvitationAcceptSerializer(serializers.Serializer):
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    password = serializers.CharField(required=False, write_only=True)
    password_confirmation = serializers.CharField(required=False, write_only=True)


class StaffInvitationAcceptResponseSerializer(serializers.Serializer):
    company_slug = serializers.CharField()
    role = serializers.CharField()
    is_active = serializers.BooleanField()


class CompanyPublicListSerializer(serializers.ModelSerializer):
    services_count = serializers.IntegerField(read_only=True)
    barbers_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Company
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "whatsapp",
            "zip_code",
            "address",
            "neighborhood",
            "city",
            "state",
            "google_maps_url",
            "latitude",
            "longitude",
            "services_count",
            "barbers_count",
        ]
        read_only_fields = fields


class CompanyPublicDetailSerializer(CompanyPublicListSerializer):
    class Meta(CompanyPublicListSerializer.Meta):
        fields = [*CompanyPublicListSerializer.Meta.fields, "google_place_id"]
        read_only_fields = fields
