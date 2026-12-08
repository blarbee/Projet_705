import os
import sys
import types
import unittest
from unittest.mock import Mock, patch

from pymongo.errors import ServerSelectionTimeoutError


os.environ["API_KEY"] = "test-api-key"
os.environ["TOKEN_SECRET"] = "test-token-secret"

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

import app as api_module
from app import app, tokens


def auth(user_id):
    """Headers of a request made for the given user."""
    return {"X-API-Key": "test-api-key", "Authorization": "Bearer " + tokens.dumps({"id": user_id})}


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
            headers=auth(1),
            json={"id": 99},
        )

        self.assertEqual(response.status_code, 400)
        fake_db.movies.update_one.assert_not_called()

    def test_forged_token_is_forbidden(self):
        response = self.client.post(
            "/api/v1/movies",
            headers={"X-API-Key": "test-api-key", "Authorization": "Bearer forged-token"},
            json={"title": "Example", "date": 2020},
        )

        self.assertEqual(response.status_code, 403)

    def test_user_list_requires_admin(self):
        fake_db.users.find_one.return_value = {"id": 2, "role": "subscriber"}

        response = self.client.get(
            "/api/v1/users",
            headers=auth(2),
        )

        self.assertEqual(response.status_code, 403)

    def test_user_list_hides_password_hash(self):
        fake_db.users.find.return_value.sort.return_value = [
            {"_id": "x", "id": 1, "login": "admin", "role": "admin", "password_hash": "h"},
        ]

        response = self.client.get(
            "/api/v1/users",
            headers=auth(1),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, [{"id": 1, "login": "admin", "role": "admin"}])

    def test_user_can_read_own_account(self):
        fake_db.users.find_one.return_value = {
            "id": 2, "login": "jane", "role": "subscriber", "password_hash": "h",
        }

        response = self.client.get(
            "/api/v1/users/2",
            headers=auth(2),
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("password_hash", response.json)

    def test_user_cannot_read_another_account(self):
        fake_db.users.find_one.return_value = {"id": 2, "role": "subscriber"}

        response = self.client.get(
            "/api/v1/users/3",
            headers=auth(2),
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_change_own_role(self):
        response = self.client.patch(
            "/api/v1/users/1",
            headers=auth(1),
            json={"role": "subscriber"},
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_role_is_rejected(self):
        response = self.client.patch(
            "/api/v1/users/2",
            headers=auth(1),
            json={"role": "superuser"},
        )

        self.assertEqual(response.status_code, 400)

    def test_admin_cannot_delete_own_account(self):
        response = self.client.delete(
            "/api/v1/users/1",
            headers=auth(1),
        )

        self.assertEqual(response.status_code, 400)

    def test_subscriber_cannot_delete_users(self):
        fake_db.users.find_one.return_value = {"id": 2, "role": "subscriber"}

        response = self.client.delete(
            "/api/v1/users/3",
            headers=auth(2),
        )

        self.assertEqual(response.status_code, 403)

    def test_signup_rejects_email_as_login(self):
        response = self.client.post(
            "/api/v1/auth/signup",
            headers={"X-API-Key": "test-api-key"},
            json={"login": "jane@example.com", "username": "Jane", "password": "pw"},
        )

        self.assertEqual(response.status_code, 400)

    def test_signup_lowercases_login_and_keeps_display_name(self):
        fake_db.users.find_one.return_value = None
        fake_db.users.insert_one.reset_mock()

        response = self.client.post(
            "/api/v1/auth/signup",
            headers={"X-API-Key": "test-api-key"},
            json={"login": " Jane.Doe ", "username": " Jane D ", "password": "pw"},
        )

        self.assertEqual(response.status_code, 201)
        saved = fake_db.users.insert_one.call_args[0][0]
        self.assertEqual(saved["login"], "jane.doe")
        self.assertEqual(saved["username"], "Jane D")

    def test_signup_duplicate_login_is_conflict(self):
        fake_db.users.find_one.return_value = {"id": 4, "login": "jane"}

        response = self.client.post(
            "/api/v1/auth/signup",
            headers={"X-API-Key": "test-api-key"},
            json={"login": "JANE", "username": "Other Jane", "password": "pw"},
        )

        self.assertEqual(response.status_code, 409)

    def test_user_cannot_add_favorite_for_someone_else(self):
        fake_db.users.find_one.return_value = {"id": 2, "role": "subscriber"}

        response = self.client.put(
            "/api/v1/users/3/favorites/1",
            headers=auth(2),
        )

        self.assertEqual(response.status_code, 403)

    def test_favorite_of_unknown_movie_is_not_found(self):
        fake_db.users.find_one.return_value = {"id": 2, "role": "subscriber"}
        fake_db.movies.find_one.return_value = None

        response = self.client.put(
            "/api/v1/users/2/favorites/99",
            headers=auth(2),
        )

        self.assertEqual(response.status_code, 404)

    def test_add_favorite_uses_add_to_set(self):
        fake_db.users.find_one.return_value = {"id": 2, "role": "subscriber"}
        fake_db.movies.find_one.return_value = {"id_film": "1"}
        fake_db.users.update_one.reset_mock()
        fake_db.users.update_one.return_value.matched_count = 1

        response = self.client.put(
            "/api/v1/users/2/favorites/1",
            headers=auth(2),
        )

        self.assertEqual(response.status_code, 204)
        update = fake_db.users.update_one.call_args[0][1]
        self.assertEqual(update, {"$addToSet": {"playlists.$.movies": 1}})

    def test_token_signed_with_another_secret_is_refused(self):
        from itsdangerous import URLSafeTimedSerializer
        forged = URLSafeTimedSerializer("guessed-secret", salt="auth-token").dumps({"id": 1})

        response = self.client.get(
            "/api/v1/auth/me",
            headers={"X-API-Key": "test-api-key", "Authorization": "Bearer " + forged},
        )

        self.assertEqual(response.status_code, 401)

    def test_me_returns_fresh_role_without_password(self):
        fake_db.users.find_one.return_value = {
            "id": 2, "login": "jane", "role": "admin", "password_hash": "h",
        }

        response = self.client.get("/api/v1/auth/me", headers=auth(2))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["role"], "admin")
        self.assertNotIn("password_hash", response.json)

    INCEPTION = {
        "Response": "True", "Title": "Inception", "Year": "2010", "Runtime": "148 min",
        "Genre": "Action, Adventure, Sci-Fi", "Director": "Christopher Nolan",
        "Actors": "Leonardo DiCaprio, Joseph Gordon-Levitt", "Plot": "A thief...",
        "Poster": "https://m.media-amazon.com/inception.jpg", "imdbRating": "8.8",
        "imdbID": "tt1375666",
    }

    def test_movie_from_omdb_converts_fields(self):
        movie = api_module.movie_from_omdb({**self.INCEPTION, "Year": "2010–2012", "Director": "N/A"})

        self.assertEqual(movie["date"], 2010)
        self.assertEqual(movie["duration_min"], 148)
        self.assertEqual(movie["genres"], ["Action", "Adventure", "Sci-Fi"])
        self.assertEqual(movie["rating"], 4.4)
        self.assertEqual(movie["director"], "")
        self.assertEqual(movie["imdb_id"], "tt1375666")

    def test_import_creates_the_movie(self):
        fake_db.movies.find_one.return_value = None
        fake_db.movies.insert_one.reset_mock()

        with patch.object(api_module, "fetch_omdb", return_value=self.INCEPTION):
            response = self.client.post(
                "/api/v1/movies/import", headers=auth(1), json={"imdb_id": "tt1375666"}
            )

        self.assertEqual(response.status_code, 201)
        saved = fake_db.movies.insert_one.call_args[0][0]
        self.assertEqual(saved["title"], "Inception")
        self.assertEqual(saved["poster_url"], "https://m.media-amazon.com/inception.jpg")

    def test_import_twice_is_conflict(self):
        fake_db.movies.find_one.return_value = {"imdb_id": "tt1375666"}

        response = self.client.post(
            "/api/v1/movies/import", headers=auth(1), json={"imdb_id": "tt1375666"}
        )

        self.assertEqual(response.status_code, 409)

    def test_import_rejects_bad_imdb_id(self):
        response = self.client.post(
            "/api/v1/movies/import", headers=auth(1), json={"imdb_id": "../etc"}
        )

        self.assertEqual(response.status_code, 400)

    def test_omdb_search_requires_admin(self):
        fake_db.users.find_one.return_value = {"id": 2, "role": "subscriber"}

        response = self.client.get("/api/v1/omdb/search?q=matrix", headers=auth(2))

        self.assertEqual(response.status_code, 403)

    def test_refresh_without_imdb_id_searches_by_title_and_year(self):
        fake_db.movies.find_one.return_value = {"_id": "x", "title": "Inception", "date": 2010}

        with patch.object(api_module, "fetch_omdb", return_value=self.INCEPTION) as fetch:
            response = self.client.post("/api/v1/movies/1/refresh", headers=auth(1))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(fetch.call_args[0][0]["t"], "Inception")
        self.assertEqual(fetch.call_args[0][0]["y"], 2010)

    def test_manual_movie_without_imdb_id_does_not_store_null(self):
        fake_db.movies.insert_one.reset_mock()

        response = self.client.post(
            "/api/v1/movies", headers=auth(1), json={"title": "Home video", "date": 2020}
        )

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("imdb_id", fake_db.movies.insert_one.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
