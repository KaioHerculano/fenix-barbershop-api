import os
from collections.abc import Mapping
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off", ""}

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


def env_bool(
    name: str,
    default: bool = False,
    *,
    environ: Mapping[str, str] | None = None,
) -> bool:
    source = os.environ if environ is None else environ
    raw = source.get(name)
    if raw is None:
        return default

    normalized = raw.strip().lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False

    raise ImproperlyConfigured(
        f"Variavel de ambiente '{name}' possui valor booleano invalido: '{raw}'."
    )


def env_int(
    name: str,
    default: int,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    source = os.environ if environ is None else environ
    raw = source.get(name)
    if raw is None or not raw.strip():
        value = default
    else:
        try:
            value = int(raw.strip())
        except ValueError as exc:
            raise ImproperlyConfigured(
                f"Variavel de ambiente '{name}' deve ser um numero inteiro."
            ) from exc

    if min_value is not None and value < min_value:
        raise ImproperlyConfigured(
            f"Variavel de ambiente '{name}' deve ser maior ou igual a {min_value}."
        )
    if max_value is not None and value > max_value:
        raise ImproperlyConfigured(
            f"Variavel de ambiente '{name}' deve ser menor ou igual a {max_value}."
        )
    return value


def env_list(
    name: str,
    default: list[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    source = os.environ if environ is None else environ
    raw = source.get(name)
    if raw is None:
        return list(default) if default is not None else []
    return [item.strip() for item in raw.split(",") if item.strip()]


def _validate_origin(origin: str, *, setting_name: str, require_https: bool) -> None:
    parsed = urlparse(origin)
    allowed_schemes = ("https",) if require_https else ("http", "https")
    if parsed.scheme not in allowed_schemes or not parsed.netloc:
        expected = "https://" if require_https else "http:// ou https://"
        raise ImproperlyConfigured(
            f"{setting_name} contem origem invalida ('{origin}'). "
            f"Use esquema {expected} com host valido."
        )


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
    for origin in csrf_trusted_origins:
        _validate_origin(
            origin,
            setting_name="CSRF_TRUSTED_ORIGINS",
            require_https=not debug,
        )

    if debug:
        return

    source = os.environ if environ is None else environ
    errors: list[str] = []

    secret = secret_key.strip()
    if (
        not secret
        or secret.lower() in INSECURE_SECRET_KEY_VALUES
        or secret.startswith("django-insecure-")
        or len(secret) < MIN_PRODUCTION_SECRET_KEY_LENGTH
        or len(set(secret)) < MIN_PRODUCTION_SECRET_KEY_UNIQUE_CHARS
    ):
        errors.append(
            "SECRET_KEY deve ser definida com valor forte (>= 50 caracteres e >= 5 "
            "caracteres unicos) e nao pode usar valores padrao ou prefixo 'django-insecure-'."
        )

    if not allowed_hosts:
        errors.append(
            "ALLOWED_HOSTS deve ser definido explicitamente quando DEBUG=False."
        )
    elif "*" in allowed_hosts:
        errors.append("ALLOWED_HOSTS nao pode conter '*' quando DEBUG=False.")

    required_db_env_vars = (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
    )
    missing_db_vars = [
        var_name
        for var_name in required_db_env_vars
        if not source.get(var_name, "").strip()
    ]
    if missing_db_vars:
        errors.append(
            "Variaveis obrigatorias de banco ausentes com DEBUG=False: "
            + ", ".join(missing_db_vars)
            + "."
        )

    db_port = database_config.get("PORT")
    if not isinstance(db_port, int) or not (1 <= db_port <= 65535):
        errors.append("POSTGRES_PORT deve estar entre 1 e 65535.")

    if not source.get("REDIS_URL", "").strip() or not redis_url.strip():
        errors.append("REDIS_URL deve ser definido explicitamente quando DEBUG=False.")

    if payment_gateway == "mercado_pago":
        if not mercado_pago_access_token.strip():
            errors.append(
                "MERCADO_PAGO_ACCESS_TOKEN e obrigatorio quando "
                "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
            )
        if not mercado_pago_webhook_secret.strip():
            errors.append(
                "MERCADO_PAGO_WEBHOOK_SECRET e obrigatorio quando "
                "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
            )
        if not payment_webhook_base_url.strip():
            errors.append(
                "PAYMENT_WEBHOOK_BASE_URL e obrigatorio quando "
                "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
            )
        else:
            parsed_webhook = urlparse(payment_webhook_base_url.strip())
            if parsed_webhook.scheme != "https" or not parsed_webhook.netloc:
                errors.append(
                    "PAYMENT_WEBHOOK_BASE_URL deve usar HTTPS valido quando "
                    "PAYMENT_GATEWAY=mercado_pago e DEBUG=False."
                )

    if errors:
        raise ImproperlyConfigured(
            "Configuracao de producao invalida:\n- " + "\n- ".join(errors)
        )
