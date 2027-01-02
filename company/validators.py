import re
from decimal import Decimal
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

GOOGLE_MAPS_HOST_EXACT = {
    "maps.google.com",
    "maps.google.com.br",
}
GOOGLE_MAPS_PATH_HOSTS = {
    "goo.gl",
    "google.com",
    "www.google.com",
    "google.com.br",
    "www.google.com.br",
}


def normalize_whatsapp(value):
    if not value or not value.strip():
        return ""
    digits = re.sub(r"\D", "", value)
    if len(digits) in (10, 11):
        digits = f"55{digits}"
    if len(digits) not in (12, 13) or not digits.startswith("55"):
        raise ValidationError(
            "Informe um WhatsApp válido com DDD (10 ou 11 dígitos, com ou sem DDI 55)."
        )
    return digits


def normalize_zip_code(value):
    if not value or not value.strip():
        return ""
    digits = re.sub(r"\D", "", value)
    if len(digits) != 8:
        raise ValidationError("CEP deve conter 8 dígitos.")
    return f"{digits[:5]}-{digits[5:]}"


def validate_google_maps_url(value):
    if not value or not value.strip():
        return ""
    cleaned = value.strip()
    parsed = urlsplit(cleaned)
    hostname = (parsed.hostname or "").lower()
    path = parsed.path or ""

    is_valid_scheme = parsed.scheme.lower() == "https"
    is_valid_host = (
        (hostname == "maps.app.goo.gl" and bool(path.strip("/")))
        or hostname in GOOGLE_MAPS_HOST_EXACT
        or (hostname in GOOGLE_MAPS_PATH_HOSTS and path.startswith("/maps"))
    )
    if not is_valid_scheme or not is_valid_host:
        raise ValidationError("Informe uma URL HTTPS oficial do Google Maps.")
    return cleaned


def validate_coordinates_pair(latitude, longitude):
    if latitude is None and longitude is None:
        return
    if latitude is None or longitude is None:
        raise ValidationError(
            "Latitude e longitude devem ser informadas em conjunto."
        )
    if latitude < Decimal("-90") or latitude > Decimal("90"):
        raise ValidationError("Latitude deve estar entre -90 e 90.")
    if longitude < Decimal("-180") or longitude > Decimal("180"):
        raise ValidationError("Longitude deve estar entre -180 e 180.")
