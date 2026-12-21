import os
from collections.abc import Mapping

from django.core.exceptions import ImproperlyConfigured

from app.config_validators import (
    INSECURE_SECRET_KEY_VALUES,
    MIN_PRODUCTION_SECRET_KEY_LENGTH,
    MIN_PRODUCTION_SECRET_KEY_UNIQUE_CHARS,
    validate_production_settings,
)

TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off", ""}

__all__ = [
    "FALSE_VALUES",
    "INSECURE_SECRET_KEY_VALUES",
    "MIN_PRODUCTION_SECRET_KEY_LENGTH",
    "MIN_PRODUCTION_SECRET_KEY_UNIQUE_CHARS",
    "TRUE_VALUES",
    "env_bool",
    "env_int",
    "env_list",
    "validate_production_settings",
]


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
