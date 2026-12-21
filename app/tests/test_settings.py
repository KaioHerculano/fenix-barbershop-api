import importlib.util
import os
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from app.config import env_bool, env_int, env_list, validate_production_settings
from app.config_validators import (
    PAYMENT_GATEWAY_VALIDATORS,
    PaymentSettings,
    validate_allowed_hosts,
    validate_csrf_trusted_origins,
    validate_database_settings,
    validate_mercado_pago_settings,
    validate_origin,
    validate_payment_settings,
    validate_redis_settings,
    validate_secret_key,
)

STRONG_TEST_SECRET = (
    "prod-test-secret-key-with-sufficient-length-and-entropy-0123456789"
)
SETTINGS_FILE = Path(__file__).resolve().parent.parent / "settings.py"


def _valid_prod_env(**overrides: str) -> dict[str, str]:
    env = {
        "DEBUG": "False",
        "SECRET_KEY": STRONG_TEST_SECRET,
        "ALLOWED_HOSTS": "api.fenixbarbershop.com,www.fenixbarbershop.com",
        "CSRF_TRUSTED_ORIGINS": "https://api.fenixbarbershop.com",
        "POSTGRES_DB": "fenix_prod",
        "POSTGRES_USER": "fenix_user",
        "POSTGRES_PASSWORD": "strong-db-password",
        "POSTGRES_HOST": "postgres",
        "POSTGRES_PORT": "5432",
        "REDIS_URL": "redis://redis:6379/0",
        "PAYMENT_GATEWAY": "internal",
    }
    env.update(overrides)
    return env


def _load_settings_module(env: dict[str, str]):
    spec = importlib.util.spec_from_file_location(
        "app._settings_under_test", SETTINGS_FILE
    )
    module = importlib.util.module_from_spec(spec)
    with (
        patch.dict(os.environ, env, clear=True),
        patch("dotenv.load_dotenv", return_value=False),
    ):
        spec.loader.exec_module(module)
    return module


class EnvParsingHelpersTests(SimpleTestCase):
    def test_env_bool_parses_truthy_falsy_and_default_values(self):
        self.assertTrue(env_bool("FLAG", environ={"FLAG": "True"}))
        self.assertTrue(env_bool("FLAG", environ={"FLAG": "1"}))
        self.assertTrue(env_bool("FLAG", environ={"FLAG": "yes"}))
        self.assertTrue(env_bool("FLAG", environ={"FLAG": "ON"}))
        self.assertFalse(env_bool("FLAG", environ={"FLAG": "False"}))
        self.assertFalse(env_bool("FLAG", environ={"FLAG": "0"}))
        self.assertFalse(env_bool("FLAG", environ={"FLAG": "off"}))
        self.assertFalse(env_bool("FLAG", environ={"FLAG": ""}))
        self.assertTrue(env_bool("MISSING", default=True, environ={}))
        self.assertFalse(env_bool("MISSING", default=False, environ={}))

    def test_env_bool_raises_for_invalid_value(self):
        with self.assertRaises(ImproperlyConfigured):
            env_bool("DEBUG", environ={"DEBUG": "maybe"})

    def test_env_int_parses_valid_and_enforces_bounds(self):
        self.assertEqual(env_int("PORT", default=5432, environ={"PORT": "5433"}), 5433)
        self.assertEqual(env_int("PORT", default=5432, environ={"PORT": ""}), 5432)
        self.assertEqual(env_int("PORT", default=5432, environ={}), 5432)

        with self.assertRaises(ImproperlyConfigured):
            env_int("PORT", default=5432, environ={"PORT": "abc"})
        with self.assertRaises(ImproperlyConfigured):
            env_int("PORT", default=5432, min_value=1, environ={"PORT": "0"})
        with self.assertRaises(ImproperlyConfigured):
            env_int("PORT", default=5432, max_value=65535, environ={"PORT": "70000"})

    def test_env_list_trims_and_ignores_blank_entries(self):
        self.assertEqual(
            env_list("HOSTS", environ={"HOSTS": " a.com , , b.com , "}),
            ["a.com", "b.com"],
        )
        self.assertEqual(env_list("HOSTS", environ={"HOSTS": "   "}), [])
        self.assertEqual(
            env_list("HOSTS", default=["localhost"], environ={}), ["localhost"]
        )


class ConfigValidatorsUnitTests(SimpleTestCase):
    def test_validate_secret_key_accepts_strong_secret(self):
        self.assertEqual(validate_secret_key(STRONG_TEST_SECRET), [])

    def test_validate_secret_key_rejects_weak_values_without_leaking_secret(self):
        invalid_secrets = [
            "",
            "   ",
            "dev-secret-key",
            "CHANGEME",
            "django-insecure-0123456789012345678901234567890123456789012345",
            "short-secret-key",
            "a" * 60,
        ]
        for secret in invalid_secrets:
            errors = validate_secret_key(secret)
            self.assertEqual(len(errors), 1)
            self.assertIn("SECRET_KEY", errors[0])
            if secret.strip():
                self.assertNotIn(secret.strip(), errors[0])

    def test_validate_origin_and_csrf_trusted_origins(self):
        validate_origin(
            "http://localhost:3000",
            setting_name="CSRF_TRUSTED_ORIGINS",
            require_https=False,
        )
        validate_csrf_trusted_origins(
            ["https://api.fenixbarbershop.com"],
            require_https=True,
        )

        with self.assertRaises(ImproperlyConfigured):
            validate_origin(
                "localhost:3000",
                setting_name="CSRF_TRUSTED_ORIGINS",
                require_https=False,
            )

        with self.assertRaises(ImproperlyConfigured):
            validate_csrf_trusted_origins(
                ["http://api.fenixbarbershop.com"],
                require_https=True,
            )

    def test_validate_allowed_hosts(self):
        self.assertEqual(validate_allowed_hosts(["api.fenixbarbershop.com"]), [])
        self.assertEqual(len(validate_allowed_hosts([])), 1)
        self.assertIn("ALLOWED_HOSTS", validate_allowed_hosts([])[0])
        self.assertEqual(len(validate_allowed_hosts(["*"])), 1)
        self.assertIn("*", validate_allowed_hosts(["api.fenixbarbershop.com", "*"])[0])

    def test_validate_database_settings(self):
        env = _valid_prod_env()
        self.assertEqual(validate_database_settings({"PORT": 5432}, environ=env), [])

        missing_errors = validate_database_settings(
            {"PORT": 5432},
            environ={"POSTGRES_DB": "fenix_prod", "POSTGRES_HOST": "postgres"},
        )
        self.assertEqual(len(missing_errors), 1)
        self.assertIn("POSTGRES_USER", missing_errors[0])
        self.assertIn("POSTGRES_PASSWORD", missing_errors[0])
        self.assertIn("POSTGRES_PORT", missing_errors[0])
        self.assertNotIn("POSTGRES_DB", missing_errors[0])

        for invalid_port in (0, 65536, None, "5432", True):
            port_errors = validate_database_settings(
                {"PORT": invalid_port}, environ=env
            )
            self.assertEqual(len(port_errors), 1)
            self.assertIn("POSTGRES_PORT", port_errors[0])

    def test_validate_redis_settings(self):
        env = _valid_prod_env()
        self.assertEqual(
            validate_redis_settings("redis://redis:6379/0", environ=env), []
        )
        self.assertEqual(
            len(validate_redis_settings("redis://redis:6379/0", environ={})), 1
        )
        self.assertEqual(len(validate_redis_settings("", environ=env)), 1)

    def test_validate_mercado_pago_settings(self):
        self.assertEqual(
            validate_mercado_pago_settings(
                access_token="mp-token",
                webhook_secret="mp-secret",
                webhook_base_url="https://api.fenixbarbershop.com",
            ),
            [],
        )

        missing_errors = validate_mercado_pago_settings(
            access_token="",
            webhook_secret="",
            webhook_base_url="",
        )
        self.assertEqual(len(missing_errors), 3)
        self.assertIn("MERCADO_PAGO_ACCESS_TOKEN", missing_errors[0])
        self.assertIn("MERCADO_PAGO_WEBHOOK_SECRET", missing_errors[1])
        self.assertIn("PAYMENT_WEBHOOK_BASE_URL", missing_errors[2])

        http_webhook_errors = validate_mercado_pago_settings(
            access_token="mp-token",
            webhook_secret="mp-secret",
            webhook_base_url="http://api.fenixbarbershop.com",
        )
        self.assertEqual(len(http_webhook_errors), 1)
        self.assertIn("HTTPS", http_webhook_errors[0])

    def test_validate_payment_settings_uses_gateway_registry(self):
        self.assertIn("mercado_pago", PAYMENT_GATEWAY_VALIDATORS)
        self.assertEqual(validate_payment_settings(payment_gateway="internal"), [])

        mp_errors = validate_payment_settings(
            payment_gateway="mercado_pago",
            mercado_pago_access_token="",
            mercado_pago_webhook_secret="",
            payment_webhook_base_url="http://api.fenixbarbershop.com",
        )
        self.assertEqual(len(mp_errors), 3)

        def fake_gateway_validator(payment_settings: PaymentSettings) -> list[str]:
            return [f"gateway={payment_settings.payment_gateway} invalido"]

        custom_errors = validate_payment_settings(
            payment_gateway="custom_pix",
            gateway_validators={"custom_pix": fake_gateway_validator},
        )
        self.assertEqual(custom_errors, ["gateway=custom_pix invalido"])


class ProductionSettingsValidationTests(SimpleTestCase):
    def test_debug_true_allows_dev_defaults_and_http_csrf_origins(self):
        validate_production_settings(
            debug=True,
            secret_key="dev-secret-key",
            allowed_hosts=["127.0.0.1", "localhost"],
            csrf_trusted_origins=["http://localhost:3000"],
            database_config={"PORT": 5432},
            redis_url="redis://redis:6379/0",
            payment_gateway="internal",
            environ={},
        )

    def test_invalid_csrf_origin_raises_even_when_debug_true(self):
        with self.assertRaises(ImproperlyConfigured):
            validate_production_settings(
                debug=True,
                secret_key="dev-secret-key",
                allowed_hosts=["localhost"],
                csrf_trusted_origins=["localhost:3000"],
                database_config={"PORT": 5432},
                redis_url="redis://redis:6379/0",
                payment_gateway="internal",
                environ={},
            )

    def test_production_rejects_http_csrf_trusted_origin(self):
        env = _valid_prod_env()
        with self.assertRaises(ImproperlyConfigured):
            validate_production_settings(
                debug=False,
                secret_key=STRONG_TEST_SECRET,
                allowed_hosts=["api.fenixbarbershop.com"],
                csrf_trusted_origins=["http://api.fenixbarbershop.com"],
                database_config={"PORT": 5432},
                redis_url="redis://redis:6379/0",
                payment_gateway="internal",
                environ=env,
            )

    def test_production_accepts_valid_configuration(self):
        env = _valid_prod_env()
        validate_production_settings(
            debug=False,
            secret_key=STRONG_TEST_SECRET,
            allowed_hosts=["api.fenixbarbershop.com"],
            csrf_trusted_origins=["https://api.fenixbarbershop.com"],
            database_config={"PORT": 5432},
            redis_url="redis://redis:6379/0",
            payment_gateway="internal",
            environ=env,
        )

    def test_production_rejects_weak_secret_key_without_leaking_value(self):
        env = _valid_prod_env()
        weak_secret = (
            "django-insecure-leaked-token-value-123456789012345678901234567890"
        )
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_production_settings(
                debug=False,
                secret_key=weak_secret,
                allowed_hosts=["api.fenixbarbershop.com"],
                csrf_trusted_origins=[],
                database_config={"PORT": 5432},
                redis_url="redis://redis:6379/0",
                payment_gateway="internal",
                environ=env,
            )

        message = str(ctx.exception)
        self.assertIn("SECRET_KEY", message)
        self.assertNotIn(weak_secret, message)

    def test_production_rejects_empty_or_wildcard_allowed_hosts(self):
        env = _valid_prod_env()
        for invalid_hosts in ([], ["*"], ["api.fenixbarbershop.com", "*"]):
            with self.assertRaises(ImproperlyConfigured) as ctx:
                validate_production_settings(
                    debug=False,
                    secret_key=STRONG_TEST_SECRET,
                    allowed_hosts=invalid_hosts,
                    csrf_trusted_origins=[],
                    database_config={"PORT": 5432},
                    redis_url="redis://redis:6379/0",
                    payment_gateway="internal",
                    environ=env,
                )
            self.assertIn("ALLOWED_HOSTS", str(ctx.exception))

    def test_production_rejects_missing_database_and_redis_env_vars(self):
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_production_settings(
                debug=False,
                secret_key=STRONG_TEST_SECRET,
                allowed_hosts=["api.fenixbarbershop.com"],
                csrf_trusted_origins=[],
                database_config={"PORT": 0},
                redis_url="",
                payment_gateway="internal",
                environ={},
            )

        message = str(ctx.exception)
        self.assertIn("POSTGRES_DB", message)
        self.assertIn("POSTGRES_PASSWORD", message)
        self.assertIn("POSTGRES_PORT", message)
        self.assertIn("REDIS_URL", message)

    def test_production_mercado_pago_requires_https_webhook_and_secrets(self):
        env = _valid_prod_env(PAYMENT_GATEWAY="mercado_pago")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            validate_production_settings(
                debug=False,
                secret_key=STRONG_TEST_SECRET,
                allowed_hosts=["api.fenixbarbershop.com"],
                csrf_trusted_origins=[],
                database_config={"PORT": 5432},
                redis_url="redis://redis:6379/0",
                payment_gateway="mercado_pago",
                mercado_pago_access_token="",
                mercado_pago_webhook_secret="",
                payment_webhook_base_url="http://api.fenixbarbershop.com",
                environ=env,
            )

        message = str(ctx.exception)
        self.assertIn("MERCADO_PAGO_ACCESS_TOKEN", message)
        self.assertIn("MERCADO_PAGO_WEBHOOK_SECRET", message)
        self.assertIn("PAYMENT_WEBHOOK_BASE_URL", message)

        validate_production_settings(
            debug=False,
            secret_key=STRONG_TEST_SECRET,
            allowed_hosts=["api.fenixbarbershop.com"],
            csrf_trusted_origins=[],
            database_config={"PORT": 5432},
            redis_url="redis://redis:6379/0",
            payment_gateway="mercado_pago",
            mercado_pago_access_token="mp-token",
            mercado_pago_webhook_secret="mp-secret",
            payment_webhook_base_url="https://api.fenixbarbershop.com",
            environ=env,
        )


class SettingsModuleHardeningTests(SimpleTestCase):
    def test_production_settings_module_applies_security_hardening(self):
        prod_env = _valid_prod_env(
            USE_X_FORWARDED_HOST="True",
            USE_SECURE_PROXY_SSL_HEADER="True",
            POSTGRES_SSLMODE="require",
            STATIC_ROOT="",
            MEDIA_ROOT="",
        )
        mod = _load_settings_module(prod_env)

        self.assertFalse(mod.DEBUG)
        self.assertEqual(
            mod.ALLOWED_HOSTS,
            ["api.fenixbarbershop.com", "www.fenixbarbershop.com"],
        )
        self.assertEqual(mod.CSRF_TRUSTED_ORIGINS, ["https://api.fenixbarbershop.com"])
        self.assertTrue(mod.USE_X_FORWARDED_HOST)
        self.assertEqual(
            mod.SECURE_PROXY_SSL_HEADER, ("HTTP_X_FORWARDED_PROTO", "https")
        )
        self.assertTrue(mod.SECURE_SSL_REDIRECT)
        self.assertTrue(mod.SESSION_COOKIE_SECURE)
        self.assertTrue(mod.CSRF_COOKIE_SECURE)
        self.assertTrue(mod.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(mod.SECURE_HSTS_SECONDS, 31536000)
        self.assertTrue(mod.SECURE_HSTS_INCLUDE_SUBDOMAINS)
        self.assertTrue(mod.SECURE_HSTS_PRELOAD)
        self.assertTrue(mod.SECURE_CONTENT_TYPE_NOSNIFF)
        self.assertEqual(mod.X_FRAME_OPTIONS, "DENY")
        self.assertEqual(mod.SECURE_REFERRER_POLICY, "same-origin")
        self.assertEqual(mod.STATIC_URL, "/static/")
        self.assertEqual(mod.STATIC_ROOT, mod.BASE_DIR / "staticfiles")
        self.assertEqual(mod.MEDIA_URL, "/media/")
        self.assertEqual(mod.MEDIA_ROOT, mod.BASE_DIR / "media")
        self.assertEqual(mod.DATABASES["default"]["NAME"], "fenix_prod")
        self.assertEqual(mod.DATABASES["default"]["USER"], "fenix_user")
        self.assertEqual(mod.DATABASES["default"]["PASSWORD"], "strong-db-password")
        self.assertEqual(mod.DATABASES["default"]["HOST"], "postgres")
        self.assertEqual(mod.DATABASES["default"]["PORT"], 5432)
        self.assertEqual(mod.DATABASES["default"]["CONN_MAX_AGE"], 60)
        self.assertTrue(mod.DATABASES["default"]["CONN_HEALTH_CHECKS"])
        self.assertEqual(mod.DATABASES["default"]["OPTIONS"]["connect_timeout"], 10)
        self.assertEqual(mod.DATABASES["default"]["OPTIONS"]["sslmode"], "require")
        self.assertEqual(
            mod.REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"],
            ["rest_framework.renderers.JSONRenderer"],
        )
        self.assertEqual(
            mod.DATABASE_ENV_DEFAULTS[False],
            {
                "POSTGRES_DB": "",
                "POSTGRES_USER": "",
                "POSTGRES_PASSWORD": "",
                "POSTGRES_HOST": "",
            },
        )

    def test_development_settings_module_preserves_local_defaults(self):
        mod = _load_settings_module({"DEBUG": "True"})

        self.assertTrue(mod.DEBUG)
        self.assertEqual(mod.ALLOWED_HOSTS, ["127.0.0.1", "localhost"])
        self.assertIsNone(mod.SECURE_PROXY_SSL_HEADER)
        self.assertFalse(mod.SECURE_SSL_REDIRECT)
        self.assertFalse(mod.SESSION_COOKIE_SECURE)
        self.assertFalse(mod.CSRF_COOKIE_SECURE)
        self.assertEqual(mod.SECURE_HSTS_SECONDS, 0)
        self.assertFalse(mod.SECURE_HSTS_INCLUDE_SUBDOMAINS)
        self.assertFalse(mod.SECURE_HSTS_PRELOAD)
        self.assertEqual(mod.DATABASES["default"]["NAME"], "postgres")
        self.assertEqual(mod.DATABASES["default"]["USER"], "postgres")
        self.assertEqual(mod.DATABASES["default"]["PASSWORD"], "postgres")
        self.assertEqual(mod.DATABASES["default"]["HOST"], "db")
        self.assertEqual(mod.DATABASES["default"]["PORT"], 5432)
        self.assertEqual(mod.DATABASES["default"]["CONN_MAX_AGE"], 0)
        self.assertFalse(mod.DATABASES["default"]["CONN_HEALTH_CHECKS"])
        self.assertNotIn("sslmode", mod.DATABASES["default"]["OPTIONS"])
        self.assertNotIn("DEFAULT_RENDERER_CLASSES", mod.REST_FRAMEWORK)

    def test_development_settings_module_allows_overriding_database_env_vars(self):
        mod = _load_settings_module(
            {
                "DEBUG": "True",
                "POSTGRES_DB": "local_custom_db",
                "POSTGRES_USER": "local_user",
                "POSTGRES_PASSWORD": "local_password",
                "POSTGRES_HOST": "127.0.0.1",
                "POSTGRES_PORT": "5433",
            }
        )

        self.assertEqual(mod.DATABASES["default"]["NAME"], "local_custom_db")
        self.assertEqual(mod.DATABASES["default"]["USER"], "local_user")
        self.assertEqual(mod.DATABASES["default"]["PASSWORD"], "local_password")
        self.assertEqual(mod.DATABASES["default"]["HOST"], "127.0.0.1")
        self.assertEqual(mod.DATABASES["default"]["PORT"], 5433)

    def test_production_settings_module_fails_fast_when_database_env_vars_missing(self):
        prod_env = _valid_prod_env()
        for key in (
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "POSTGRES_HOST",
        ):
            prod_env.pop(key)

        with self.assertRaises(ImproperlyConfigured) as ctx:
            _load_settings_module(prod_env)

        message = str(ctx.exception)
        self.assertIn("POSTGRES_DB", message)
        self.assertIn("POSTGRES_USER", message)
        self.assertIn("POSTGRES_PASSWORD", message)
        self.assertIn("POSTGRES_HOST", message)

    def test_production_settings_module_fails_fast_when_misconfigured(self):
        with self.assertRaises(ImproperlyConfigured):
            _load_settings_module({"DEBUG": "False"})

    def test_settings_test_preserves_http_test_compatibility(self):
        self.assertFalse(settings.SECURE_SSL_REDIRECT)
        self.assertFalse(settings.SESSION_COOKIE_SECURE)
        self.assertFalse(settings.CSRF_COOKIE_SECURE)
        self.assertEqual(settings.SECURE_HSTS_SECONDS, 0)
        self.assertEqual(settings.DATABASES["default"]["CONN_MAX_AGE"], 0)
