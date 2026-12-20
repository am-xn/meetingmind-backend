import unittest

from pydantic import ValidationError

from app.core.config import Settings


class ProductionSettingsTests(unittest.TestCase):
    def test_production_rejects_default_secret(self):
        with self.assertRaises(ValidationError):
            Settings(environment="production", secret_key="dev-secret-change-me")

    def test_production_rejects_example_secret(self):
        with self.assertRaises(ValidationError):
            Settings(
                environment="production",
                secret_key="change-this-to-a-long-random-string",
            )

    def test_production_accepts_a_long_secret(self):
        settings = Settings(
            environment="production",
            secret_key="a-long-random-secret-with-more-than-32-characters",
        )

        self.assertEqual(settings.environment, "production")


if __name__ == "__main__":
    unittest.main()
