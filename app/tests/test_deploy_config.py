import runpy
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase


class DeployConfigTests(SimpleTestCase):
    def test_whitenoise_middleware_is_registered_after_security_middleware(self):
        security_index = settings.MIDDLEWARE.index(
            "django.middleware.security.SecurityMiddleware"
        )
        whitenoise_index = settings.MIDDLEWARE.index(
            "whitenoise.middleware.WhiteNoiseMiddleware"
        )
        self.assertEqual(whitenoise_index, security_index + 1)

    def test_staticfiles_storage_uses_whitenoise_compressed_storage(self):
        self.assertEqual(
            settings.STORAGES["staticfiles"]["BACKEND"],
            "whitenoise.storage.CompressedStaticFilesStorage",
        )

    def test_gunicorn_config_uses_defaults_and_env_overrides(self):
        config_path = str(settings.BASE_DIR / "gunicorn.conf.py")

        with patch.dict("os.environ", {}, clear=True):
            defaults = runpy.run_path(config_path)
            self.assertEqual(defaults["bind"], "0.0.0.0:8000")
            self.assertEqual(defaults["workers"], 3)
            self.assertEqual(defaults["threads"], 2)
            self.assertEqual(defaults["timeout"], 60)

        with patch.dict(
            "os.environ",
            {
                "GUNICORN_BIND": "127.0.0.1:9000",
                "GUNICORN_WORKERS": "4",
                "GUNICORN_THREADS": "3",
                "GUNICORN_TIMEOUT": "90",
            },
            clear=True,
        ):
            overridden = runpy.run_path(config_path)
            self.assertEqual(overridden["bind"], "127.0.0.1:9000")
            self.assertEqual(overridden["workers"], 4)
            self.assertEqual(overridden["threads"], 3)
            self.assertEqual(overridden["timeout"], 90)
