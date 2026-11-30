import unittest

from sqlalchemy.engine import URL

from postgres_test_config import validate_postgres_test_url


class PostgreSQLTestURLValidationTests(unittest.TestCase):
    def test_accepts_explicit_isolated_database_on_loopback(self):
        for host in ("localhost", "127.0.0.1", "[::1]"):
            with self.subTest(host=host):
                url = validate_postgres_test_url(
                    f"postgresql+psycopg://tester:local-only@{host}:5432/companyos_test"
                )
                self.assertIsInstance(url, URL)
                self.assertEqual(url.database, "companyos_test")

    def test_rejects_missing_or_malformed_urls(self):
        for value in (None, "", "not a URL"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_postgres_test_url(value)

    def test_rejects_wrong_driver_database_and_implicit_database(self):
        for value in (
            "sqlite:///companyos_test",
            "postgresql+psycopg://tester@localhost/companyos",
            "postgresql+psycopg://tester@localhost/",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_postgres_test_url(value)

    def test_rejects_remote_and_destination_overriding_urls(self):
        for value in (
            "postgresql+psycopg://tester@db.example.com/companyos_test",
            "postgresql+psycopg://tester@localhost/companyos_test?hostaddr=203.0.113.10",
            "postgresql+psycopg://tester@localhost/companyos_test?service=remote",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_postgres_test_url(value)


if __name__ == "__main__":
    unittest.main()
