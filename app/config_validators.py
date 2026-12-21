import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

INSECURE_SECRET_KEY_VALUES = {
    "secret_key",
    "sua_key",
    "changeme",
    "change-me",
    "insecure",
    "dev-secret-key",
}
MIN_PRODUCTION_SECRET_KEY_LENGTH = 50
MIN_PRODUCTION_SECRET_KEY_UNIQUE_CHARS = 5

REQUIRED_DB_ENV_VARS = (
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
)
MIN_PORT = 1
MAX_PORT = 65535


@dataclass(frozen=True)
class PaymentSettings:
    payment_gateway: str
    mercado_pago_access_token: str = ""
    mercado_pago_webhook_secret: str = ""
    payment_webhook_base_url: str = ""


PaymentGatewayValidator = Callable[[PaymentSettings], list[str]]


def _is_valid_origin(origin: str, *, require_https: bool) -> bool:
    parsed = urlparse(origin)
    allowed_schemes = ("https",) if require_https else ("http", "https")
    return parsed.scheme in allowed_schemes and bool(parsed.netloc)


def validate_origin(origin: str, *, setting_name: str, require_https: bool) -> None:
    if not _is_valid_origin(origin, require_https=require_https):
        expected = "https://" if require_https else "http:// ou https://"
        raise ImproperlyConfigured(
            f"{setting_name} contem origem invalida ('{origin}'). "
            f"Use esquema {expected} com host valido."
        )


def validate_csrf_trusted_origins(
    csrf_trusted_origins: Sequence[str],
    *,
    require_https: bool,
) -> None:
    for origin in csrf_trusted_origins:
        validate_origin(
            origin,
            setting_name="CSRF_TRUSTED_ORIGINS",
            require_https=require_https,
        )


def validate_secret_key(secret_key: str) -> list[str]:
    secret = secret_key.strip()
    if (
        not secret
        or secret.lower() in INSECURE_SECRET_KEY_VALUES
        or secret.startswith("django-insecure-")
        or len(secret) < MIN_PRODUCTION_SECRET_KEY_LENGTH
        or len(set(secret)) < MIN_PRODUCTION_SECRET_KEY_UNIQUE_CHARS
    ):
        return [
            "SECRET_KEY deve ser definida com valor forte (>= 50 caracteres e >= 5 "
            "caracteres unicos) e nao pode usar valores padrao ou prefixo 'django-insecure-'."
        ]
    return []


def validate_allowed_hosts(allowed_hosts: Sequence[str]) -> list[str]:
    if not allowed_hosts:
        return [
            "ALLOWED_HOSTS deve ser definido explicitamente quando DEBUG=False.",
        ]
    if "*" in allowed_hosts:
        return ["ALLOWED_HOSTS nao pode conter '*' quando DEBUG=False."]
    return []


def validate_database_settings(
    database_config: Mapping[str, object],
    *,
    environ: Mapping[str, str],
) -> list[str]:
    errors: list[str] = []
    missing_db_vars = [
        var_name
        for var_name in REQUIRED_DB_ENV_VARS
        if not environ.get(var_name, "").strip()
    ]
    if missing_db_vars:
        errors.append(
            "Variaveis obrigatorias de banco ausentes com DEBUG=False: "
            + ", ".join(missing_db_vars)
            + "."
        )

    db_port = database_config.get("PORT")
    if (
        isinstance(db_port, bool)
        or not isinstance(db_port, int)
        or not (MIN_PORT <= db_port <= MAX_PORT)
    ):
        errors.append("POSTGRES_PORT deve estar entre 1 e 65535.")

    return errors


def validate_redis_settings(
    redis_url: str,
    *,
    environ: Mapping[str, str],
) -> list[str]:
    if not environ.get("REDIS_URL", "").strip() or not redis_url.strip():
        return ["REDIS_URL deve ser definido explicitamente quando DEBUG=False."]
    return []


def validate_mercado_pago_settings(
    *,
    access_token: str,
    webhook_secret: str,
    webhook_base_url: str,
) -> list[str]:
    errors: list[str] = []
    if not access_token.strip():
        errors.append(
            "MERCADO_PAGO_ACCESS_TOKEN e obrigatorio quando "
            "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
        )
    if not webhook_secret.strip():
        errors.append(
            "MERCADO_PAGO_WEBHOOK_SECRET e obrigatorio quando "
            "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
        )
    normalized_webhook_url = webhook_base_url.strip()
    if not normalized_webhook_url:
        errors.append(
            "PAYMENT_WEBHOOK_BASE_URL e obrigatorio quando "
            "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
        )
    elif not _is_valid_origin(normalized_webhook_url, require_https=True):
        errors.append(
            "PAYMENT_WEBHOOK_BASE_URL deve usar HTTPS valido quando "
            "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
        )
    return errors


def _validate_mercado_pago_gateway(payment_settings: PaymentSettings) -> list[str]:
    return validate_mercado_pago_settings(
        access_token=payment_settings.mercado_pago_access_token,
        webhook_secret=payment_settings.mercado_pago_webhook_secret,
        webhook_base_url=payment_settings.payment_webhook_base_url,
    )


PAYMENT_GATEWAY_VALIDATORS: dict[str, PaymentGatewayValidator] = {
    "mercado_pago": _validate_mercado_pago_gateway,
}


def validate_payment_settings(
    *,
    payment_gateway: str,
    mercado_pago_access_token: str = "",
    mercado_pago_webhook_secret: str = "",
    payment_webhook_base_url: str = "",
    gateway_validators: Mapping[str, PaymentGatewayValidator] | None = None,
) -> list[str]:
    registry = (
        PAYMENT_GATEWAY_VALIDATORS if gateway_validators is None else gateway_validators
    )
    validator = registry.get(payment_gateway)
    if validator is None:
        return []

    payment_settings = PaymentSettings(
        payment_gateway=payment_gateway,
        mercado_pago_access_token=mercado_pago_access_token,
        mercado_pago_webhook_secret=mercado_pago_webhook_secret,
        payment_webhook_base_url=payment_webhook_base_url,
    )
    return validator(payment_settings)


def validate_production_settings(
    *,
    debug: bool,
    secret_key: str,
    allowed_hosts: list[str],
    csrf_trusted_origins: list[str],
    database_config: Mapping[str, object],
    redis_url: str,
    payment_gateway: str,
    mercado_pago_access_token: str = "",
    mercado_pago_webhook_secret: str = "",
    payment_webhook_base_url: str = "",
    environ: Mapping[str, str] | None = None,
) -> None:
    """Valida variaveis e configuracoes criticas em modo producao (DEBUG=False)."""
    validate_csrf_trusted_origins(
        csrf_trusted_origins,
        require_https=not debug,
    )

    if debug:
        return

    source = os.environ if environ is None else environ
    errors: list[str] = [
        *validate_secret_key(secret_key),
        *validate_allowed_hosts(allowed_hosts),
        *validate_database_settings(database_config, environ=source),
        *validate_redis_settings(redis_url, environ=source),
        *validate_payment_settings(
            payment_gateway=payment_gateway,
            mercado_pago_access_token=mercado_pago_access_token,
            mercado_pago_webhook_secret=mercado_pago_webhook_secret,
            payment_webhook_base_url=payment_webhook_base_url,
        ),
    ]

    if errors:
        raise ImproperlyConfigured(
            "Configuracao de producao invalida:\n- " + "\n- ".join(errors)
        )
