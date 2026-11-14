import unittest

from pydantic import ValidationError

from app.config import Settings


class SecurityConfigurationTests(unittest.TestCase):
    def test_cors_origins_are_explicit_normalized_and_deduplicated(self):
        settings = Settings(
            CORS_ALLOWED_ORIGINS=[
                "https://companyos.example/",
                "https://companyos.example",
            ]
        )

        self.assertEqual(
            settings.CORS_ALLOWED_ORIGINS,
            ["https://companyos.example"],
        )
        self.assertFalse(settings.CORS_ALLOW_CREDENTIALS)

    def test_wildcard_and_non_http_cors_origins_are_rejected(self):
        for origins in (["*"], ["file:///companyos"], []):
            with self.subTest(origins=origins), self.assertRaises(ValidationError):
                Settings(CORS_ALLOWED_ORIGINS=origins)


if __name__ == "__main__":
    unittest.main()
