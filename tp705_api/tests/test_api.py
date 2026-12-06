import os
import sys
import types
import unittest
from unittest.mock import Mock

from pymongo.errors import ServerSelectionTimeoutError


os.environ["API_KEY"] = "test-api-key"

fake_db = types.ModuleType("db")
fake_db.users = Mock()
fake_db.users.find_one.return_value = {"id": 1, "role": "admin"}
fake_db.movies = Mock()
fake_db.movies.find.return_value = []
fake_db.client = types.SimpleNamespace(
    admin=types.SimpleNamespace(command=Mock())
)
fake_db.create_indexes = Mock()
fake_db.next_id = Mock(return_value=1)
sys.modules["db"] = fake_db

from app import app


class ApiValidationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        fake_db.users.find_one.reset_mock()
        fake_db.users.find_one.return_value = {"id": 1, "role": "admin"}
        fake_db.movies.find.reset_mock(return_value=True)
        fake_db.client.admin.command.reset_mock()
        fake_db.client.admin.command.side_effect = None

    def test_health_reports_database_unavailable(self):
        fake_db.client.admin.command.side_effect = ServerSelectionTimeoutError("offline")

        response = self.client.get("/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["error"], "Database unavailable")

    def test_invalid_year_returns_bad_request(self):
        response = self.client.get(
            "/api/v1/movies?year=not-a-year",
            headers={"X-API-Key": "test-api-key"},
        )

        self.assertEqual(response.status_code, 400)
        fake_db.movies.find.assert_not_called()

    def test_movie_update_rejects_identity_fields(self):
        response = self.client.patch(
            "/api/v1/movies/1",
            headers={"X-API-Key": "test-api-key", "X-User-Id": "1"},
            json={"id": 99},
        )

        self.assertEqual(response.status_code, 400)
        fake_db.movies.update_one.assert_not_called()

    def test_non_numeric_admin_header_is_forbidden(self):
        response = self.client.post(
            "/api/v1/movies",
            headers={"X-API-Key": "test-api-key", "X-User-Id": "not-an-id"},
            json={"title": "Example", "date": 2020},
        )

        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
