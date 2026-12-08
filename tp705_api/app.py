import os
import datetime
import re
from functools import wraps

from flask import Flask, request, jsonify
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash, check_password_hash
from pymongo.errors import DuplicateKeyError, PyMongoError

import db

app = Flask(__name__)

LOGIN_PATTERN = re.compile(r"[A-Za-z0-9._-]{3,30}")

API_KEY = os.environ.get("API_KEY")
if not API_KEY:
    raise RuntimeError("API_KEY must be configured")

# Signs the tokens given at login. Only the API knows this secret, so a
# token cannot be forged even by someone who knows the API key.
TOKEN_SECRET = os.environ.get("TOKEN_SECRET")
if not TOKEN_SECRET:
    raise RuntimeError("TOKEN_SECRET must be configured")
TOKEN_MAX_AGE = 12 * 3600  # seconds
tokens = URLSafeTimedSerializer(TOKEN_SECRET, salt="auth-token")


# ---------------------------------------------------------------------------
# Small helper functions
# ---------------------------------------------------------------------------

def error(message, code):
    """Always the same error format, as required by the spec."""
    return jsonify({"error": message, "code": code}), code


def json_object():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def api_key_required(func):
    """Decorator: checks the X-API-Key header before running the route."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        if request.headers.get("X-API-Key") != API_KEY:
            return error("Invalid or missing API key", 401)
        return func(*args, **kwargs)
    return wrapper


def requesting_user():
    """Returns the user of the "Authorization: Bearer <token>" header, or
    None if the token is missing, forged, expired or the user is gone.
    The role is read from the database, so a change applies at once."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        data = tokens.loads(header[len("Bearer "):], max_age=TOKEN_MAX_AGE)
    except BadSignature:  # also raised when the token has expired
        return None
    user_id = data.get("id") if isinstance(data, dict) else None
    return db.users.find_one({"id": user_id}) if isinstance(user_id, int) else None


def admin_role_required(func):
    """Decorator: checks that the user of the token has the admin role."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        user = requesting_user()
        if not user or user.get("role") != "admin":
            return error("Access restricted to administrators", 403)
        return func(*args, **kwargs)
    return wrapper


def public_movie(movie):
    """Removes the internal _id field before returning a movie."""
    movie = dict(movie)
    movie.pop("_id", None)
    return movie


def movie_match_query(movie_id):
    """Matches both the legacy integer id and the new id_film string field."""
    return {"$or": [{"id": movie_id}, {"id_film": str(movie_id)}]}


def public_user(user):
    """Removes _id and the hashed password before returning a user."""
    user = dict(user)
    user.pop("_id", None)
    user.pop("password_hash", None)
    return user


# ---------------------------------------------------------------------------
# Health check (no API key needed, used by HAProxy)
# ---------------------------------------------------------------------------

@app.route("/health")
def health():
    try:
        db.client.admin.command("ping")
    except PyMongoError:
        return error("Database unavailable", 503)
    return jsonify({"status": "ok"}), 200


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

@app.route("/api/v1/auth/signup", methods=["POST"])
@api_key_required
def signup():
    data = json_object()
    if data is None:
        return error("Expected a JSON object", 400)
    login = data.get("login")
    password = data.get("password")
    username = data.get("username")

    # The login identifies the account: unique, case-insensitive, no spaces.
    if not isinstance(login, str) or not LOGIN_PATTERN.fullmatch(login.strip()):
        return error(
            "Login must be 3 to 30 characters: letters, digits, '.', '_' or '-'", 400
        )
    login = login.strip().lower()

    # The username is only the display name: it does not have to be unique.
    if username is None or (isinstance(username, str) and not username.strip()):
        username = login
    if not isinstance(username, str) or len(username.strip()) > 30:
        return error("Display name must be 30 characters or fewer", 400)
    username = username.strip()

    if not isinstance(password, str) or not password:
        return error("Password is required", 400)

    if db.users.find_one({"login": login}):
        return error("This login already exists", 409)

    new_user = {
        "id": db.next_id("users"),
        "login": login,
        "username": username,
        "password_hash": generate_password_hash(password),
        "role": "subscriber",
        "playlists": [{"name": "Liked Movies", "movies": []}],
        "history": [],
        "ratings": {},
        "signup_date": datetime.date.today().isoformat(),
    }
    try:
        db.users.insert_one(new_user)
    except DuplicateKeyError:
        return error("This login already exists", 409)
    return jsonify(public_user(new_user)), 201


@app.route("/api/v1/auth/login", methods=["POST"])
@api_key_required
def login():
    data = json_object()
    if data is None:
        return error("Expected a JSON object", 400)
    login_value = data.get("login")
    password = data.get("password")

    user = (
        db.users.find_one({"login": login_value.strip().lower()})
        if isinstance(login_value, str)
        else None
    )
    password_value = password if isinstance(password, str) else ""
    if not user or not check_password_hash(user["password_hash"], password_value):
        return error("Incorrect login or password", 401)

    return jsonify({
        "id": user["id"],
        "role": user["role"],
        "username": user.get("username") or user["login"],
        "token": tokens.dumps({"id": user["id"]}),
    }), 200


@app.route("/api/v1/auth/me", methods=["GET"])
@api_key_required
def me():
    """The account of the token's owner, with a fresh role."""
    user = requesting_user()
    if not user:
        return error("Missing, invalid or expired token", 401)
    return jsonify(public_user(user)), 200


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def is_self_or_admin(requester, user_id):
    return bool(requester) and (requester.get("id") == user_id or requester.get("role") == "admin")


@app.route("/api/v1/users", methods=["GET"])
@api_key_required
@admin_role_required
def list_users():
    return jsonify([public_user(u) for u in db.users.find().sort("id", 1)]), 200


@app.route("/api/v1/users/<int:user_id>", methods=["GET"])
@api_key_required
def get_user(user_id):
    """A user can read their own account; an admin can read any account."""
    requester = requesting_user()
    if not is_self_or_admin(requester, user_id):
        return error("Access restricted to this user or an administrator", 403)
    user = requester if requester.get("id") == user_id else db.users.find_one({"id": user_id})
    if not user:
        return error(f"User {user_id} not found", 404)
    return jsonify(public_user(user)), 200


@app.route("/api/v1/users/<int:user_id>", methods=["PATCH"])
@api_key_required
@admin_role_required
def update_user_role(user_id):
    data = json_object()
    role = data.get("role") if data else None
    if role not in ("admin", "subscriber"):
        return error("The field 'role' must be 'admin' or 'subscriber'", 400)
    if requesting_user()["id"] == user_id:
        return error("You cannot change your own role", 400)
    result = db.users.update_one({"id": user_id}, {"$set": {"role": role}})
    if result.matched_count == 0:
        return error(f"User {user_id} not found", 404)
    return jsonify(public_user(db.users.find_one({"id": user_id}))), 200


@app.route("/api/v1/users/<int:user_id>", methods=["DELETE"])
@api_key_required
@admin_role_required
def delete_user(user_id):
    if requesting_user()["id"] == user_id:
        return error("You cannot delete your own account", 400)
    result = db.users.delete_one({"id": user_id})
    if result.deleted_count == 0:
        return error(f"User {user_id} not found", 404)
    return "", 204


# ---------------------------------------------------------------------------
# Favorites (the "Liked Movies" playlist)
# ---------------------------------------------------------------------------

FAVORITES = "Liked Movies"


@app.route("/api/v1/users/<int:user_id>/favorites/<int:movie_id>", methods=["PUT"])
@api_key_required
def add_favorite(user_id, movie_id):
    if not is_self_or_admin(requesting_user(), user_id):
        return error("Access restricted to this user or an administrator", 403)
    if not db.movies.find_one(movie_match_query(movie_id)):
        return error(f"Movie {movie_id} not found", 404)

    result = db.users.update_one(
        {"id": user_id, "playlists.name": FAVORITES},
        {"$addToSet": {"playlists.$.movies": movie_id}},
    )
    if result.matched_count == 0:
        # Older accounts may not have the playlist yet: create it.
        result = db.users.update_one(
            {"id": user_id},
            {"$push": {"playlists": {"name": FAVORITES, "movies": [movie_id]}}},
        )
        if result.matched_count == 0:
            return error(f"User {user_id} not found", 404)
    return "", 204


@app.route("/api/v1/users/<int:user_id>/favorites/<int:movie_id>", methods=["DELETE"])
@api_key_required
def remove_favorite(user_id, movie_id):
    if not is_self_or_admin(requesting_user(), user_id):
        return error("Access restricted to this user or an administrator", 403)
    db.users.update_one(
        {"id": user_id, "playlists.name": FAVORITES},
        {"$pull": {"playlists.$.movies": movie_id}},
    )
    return "", 204


# ---------------------------------------------------------------------------
# Movies
# ---------------------------------------------------------------------------

@app.route("/api/v1/movies", methods=["GET"])
@api_key_required
def list_movies():
    query = {}

    q = request.args.get("q")
    if q:
        if len(q) > 100:
            return error("Search query must be 100 characters or fewer", 400)
        q = re.escape(q)
        query["$or"] = [
            {"title": {"$regex": q, "$options": "i"}},
            {"director": {"$regex": q, "$options": "i"}},
            {"cast": {"$regex": q, "$options": "i"}},
        ]

    genre = request.args.get("genre")
    if genre:
        query["genres"] = genre

    year = request.args.get("year")
    if year:
        try:
            year = int(year)
        except ValueError:
            return error("Year must be an integer", 400)
        query["$and"] = [{"$or": [{"date": year}, {"year": year}]}]

    results = db.movies.find(query)
    return jsonify([public_movie(m) for m in results]), 200




@app.route("/api/v1/movies/<int:movie_id>", methods=["GET"])
@api_key_required
def get_movie(movie_id):
    movie = db.movies.find_one(movie_match_query(movie_id))
    if not movie:
        return error(f"Movie {movie_id} not found", 404)
    return jsonify(public_movie(movie)), 200




@app.route("/api/v1/movies", methods=["POST"])
@api_key_required
@admin_role_required
def add_movie():
    data = json_object()
    if data is None:
        return error("Expected a JSON object", 400)
    title = data.get("title")
    year = data.get("date", data.get("year"))

    if not isinstance(title, str) or not title.strip():
        return error("The fields 'title' and 'date' are required", 400)
    if not isinstance(year, int) or isinstance(year, bool):
        return error("The field 'date' must be an integer", 400)

    movie_id = db.next_id("movies")
    movie_id_film = str(data.get("id_film", movie_id))
    poster_url = data.get("poster_url", data.get("poster", "/static/img/no-poster.png"))

    new_movie = {
        "id": movie_id,
        "id_film": movie_id_film,
        "title": title,
        "date": year,
        "director": data.get("director", ""),
        "cast": data.get("cast", []),
        "genres": data.get("genres", []),
        "duration_min": data.get("duration_min", 0),
        "synopsis": data.get("synopsis", ""),
        "poster": poster_url,
        "poster_url": poster_url,
        "imdb_id": data.get("imdb_id"),
        "rating": data.get("rating", 0),
        "date_added": datetime.date.today().isoformat(),
    }
    db.movies.insert_one(new_movie)
    return jsonify(public_movie(new_movie)), 201




@app.route("/api/v1/movies/<int:movie_id>", methods=["PUT", "PATCH"])
@api_key_required
@admin_role_required
def update_movie(movie_id):
    data = json_object()
    if data is None:
        return error("Expected a JSON object", 400)
    allowed_fields = {
        "title", "date", "year", "director", "cast", "genres", "duration_min",
        "synopsis", "poster", "poster_url", "imdb_id", "rating", "date_added",
    }
    if not data or not set(data).issubset(allowed_fields):
        return error("Movie update contains no fields or unsupported fields", 400)
    if "title" in data and (
        not isinstance(data["title"], str) or not data["title"].strip()
    ):
        return error("The field 'title' must be a non-empty string", 400)
    for field in ("date", "year", "duration_min"):
        if field in data and (
            not isinstance(data[field], int) or isinstance(data[field], bool)
        ):
            return error(f"The field '{field}' must be an integer", 400)
    if "rating" in data and (
        not isinstance(data["rating"], (int, float))
        or isinstance(data["rating"], bool)
        or not 0 <= data["rating"] <= 5
    ):
        return error("The field 'rating' must be between 0 and 5", 400)
    for field in ("cast", "genres"):
        if field in data and not isinstance(data[field], list):
            return error(f"The field '{field}' must be a list", 400)
    result = db.movies.update_one(movie_match_query(movie_id), {"$set": data})
    if result.matched_count == 0:
        return error(f"Movie {movie_id} not found", 404)

    movie = db.movies.find_one(movie_match_query(movie_id))
    return jsonify(public_movie(movie)), 200




@app.route("/api/v1/movies/<int:movie_id>", methods=["DELETE"])
@api_key_required
@admin_role_required
def delete_movie(movie_id):
    result = db.movies.delete_one(movie_match_query(movie_id))
    if result.deleted_count == 0:
        return error(f"Movie {movie_id} not found", 404)

    # Also remove this movie from every user's playlists
    db.users.update_many(
        {},
        {"$pull": {"playlists.$[].movies": movie_id}},
    )
    return "", 204


# ---------------------------------------------------------------------------
# Catalog (home page)
# ---------------------------------------------------------------------------

@app.route("/api/v1/catalog", methods=["GET"])
@api_key_required
def catalog():
    new_releases = list(db.movies.find().sort("date_added", -1).limit(10))
    top_rated = list(db.movies.find().sort("rating", -1).limit(10))

    all_genres = db.movies.distinct("genres")
    genre_rows = {
        genre: [public_movie(m) for m in db.movies.find({"genres": genre}).limit(10)]
        for genre in all_genres
    }

    return jsonify({
        "new_releases": [public_movie(m) for m in new_releases],
        "top_rated": [public_movie(m) for m in top_rated],
        "genres": genre_rows,
    }), 200


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

db.create_indexes()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)