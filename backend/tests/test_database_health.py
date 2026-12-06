import unittest
from unittest.mock import MagicMock

from sqlalchemy.exc import SQLAlchemyError

from app.database import get_db
from app.main import app
from support import isolated_test_client


class DatabaseHealthRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = isolated_test_client(app)
        self.session = MagicMock()
        app.dependency_overrides[get_db] = lambda: self.session

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)

    def test_returns_healthy_when_database_query_succeeds(self):
        response = self.client.get("/health/database")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "healthy", "database": "connected"},
        )
        self.session.execute.assert_called_once()

    def test_returns_service_unavailable_when_database_query_fails(self):
        self.session.execute.side_effect = SQLAlchemyError("connection details")

        with self.assertLogs("app.routes.health", level="ERROR"):
            response = self.client.get("/health/database")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"],
            "The database is currently unavailable.",
        )
        self.assertNotIn("connection details", response.text)


if __name__ == "__main__":
    unittest.main()
