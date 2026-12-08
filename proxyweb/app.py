import os
import secrets
from functools import wraps

import requests
from flask import Flask, abort, flash, g, render_template, request, redirect, url_for, session
from markupsafe import escape

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

# The web interface never touches the database: every read or write goes
# through the API (tp705_api), which talks to MongoDB.
API_URL = os.environ.get("API_URL", "http://10.11.3.51:5000").rstrip("/")
API_KEY = os.environ.get("API_KEY", "")
API_TIMEOUT = 5


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def api(method, path, **kwargs):
    """Calls the API with the key and, if logged in, the user's token."""
    headers = {"X-API-Key": API_KEY}
    if session.get("token"):
        headers["Authorization"] = "Bearer " + session["token"]
    try:
        response = requests.request(
            method, API_URL + path, headers=headers, timeout=API_TIMEOUT, **kwargs
        )
    except requests.RequestException as exc:
        raise ApiError(503, "The API is unreachable.") from exc

    if response.status_code >= 400:
        try:
            message = response.json().get("error")
        except ValueError:
            message = None
        raise ApiError(response.status_code, message or f"API error {response.status_code}.")
    return response.json() if response.content else None


@app.errorhandler(ApiError)
def handle_api_error(error):
    return f"<h1>Error {error.status}</h1><p>{escape(error.message)}</p>", error.status


@app.before_request
def load_user():
    """Asks the API who is logged in, on every page: a role change or a
    deleted account is seen at once, and an expired token logs out."""
    g.user = None
    if not session.get("token"):
        return
    try:
        user = api("GET", "/api/v1/auth/me")
    except ApiError as api_error:
        if api_error.status == 401:
            session.pop("token", None)
        return
    user["username"] = user.get("username") or user.get("login")
    g.user = user


def current_user():
    return g.get("user")


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if current_user() is None:
            session.clear()
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped_view


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped_view(*args, **kwargs):
        # The API checks the role again, this only avoids useless calls.
        if current_user().get("role") != "admin":
            return "<h1>Forbidden</h1>", 403
        return view(*args, **kwargs)
    return wrapped_view


def csrf_token():
    """One random token per session, checked on every POST form."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


@app.before_request
def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        expected = session.get("csrf_token")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Invalid form token, reload the page and try again.")


@app.context_processor
def inject_current_user():
    return {"current_user": current_user(), "csrf_token": csrf_token}


def movie_from_form():
    title = request.form.get("title", "").strip()
    if not title:
        raise ValueError("Title is required.")

    try:
        date = int(request.form.get("date", ""))
        duration = int(request.form.get("duration_min", ""))
        rating = float(request.form.get("rating", ""))
    except ValueError as error:
        raise ValueError("Year, duration, and rating must be valid numbers.") from error

    if duration <= 0 or not 0 <= rating <= 5:
        raise ValueError("Duration must be positive and rating must be between 0 and 5.")

    return {
        "title": title,
        "date": date,
        "duration_min": duration,
        "director": request.form.get("director", "").strip(),
        "genres": [item.strip() for item in request.form.get("genres", "").split(",") if item.strip()],
        "cast": [item.strip() for item in request.form.get("cast", "").split(",") if item.strip()],
        "rating": rating,
        "synopsis": request.form.get("synopsis", "").strip(),
        "poster_url": request.form.get("poster_url", "").strip(),
    }


@app.route("/")
def home():
    query = request.args.get("q", "").strip()
    movies = api("GET", "/api/v1/movies", params={"q": query} if query else None)
    return render_template("home.html", genres=group_by_genre(movies), query=query)


def group_by_genre(movies):
    """One row per genre, in alphabetical order, movies sorted by title.
    A movie with several genres is in each of their rows; movies without
    a genre go to "Other", shown last."""
    rows = {}
    for movie in movies:
        for genre in movie.get("genres") or ["Other"]:
            rows.setdefault(genre, []).append(movie)
    return [
        (genre, sorted(rows[genre], key=lambda m: str(m.get("title", "")).casefold()))
        for genre in sorted(rows, key=lambda g: (g == "Other", g.casefold()))
    ]


@app.route("/profile")
@login_required
def profile():
    user = dict(current_user())
    # Playlists store movie ids: add the titles for display.
    titles = {}
    for movie in api("GET", "/api/v1/movies"):
        for key in ("id", "id_film"):
            if movie.get(key) is not None:
                titles[str(movie[key])] = movie.get("title")
    user["playlists"] = [
        {
            **playlist,
            "movies": [
                {"id": m, "title": titles.get(str(m), f"Movie {m}")}
                for m in playlist.get("movies", [])
            ],
        }
        for playlist in user.get("playlists", [])
    ]
    return render_template("profile.html", user=user, login=user.get("login"))


@app.route("/manage")
@admin_required
def manage():
    movies = api("GET", "/api/v1/movies")
    users = api("GET", "/api/v1/users")
    for user in users:
        user["username"] = user.get("username") or user.get("login")
    return render_template("manage.html", movies=movies, users=users)


@app.route("/movies/<int:movie_id>")
def movie_details(movie_id):
    movie = api("GET", f"/api/v1/movies/{movie_id}")
    is_favorite = False
    if current_user():
        is_favorite = movie_id in favorite_ids(current_user())
    return render_template("movie_details.html", movie=movie, is_favorite=is_favorite)


FAVORITES = "Liked Movies"


def favorite_ids(user):
    for playlist in user.get("playlists", []):
        if playlist.get("name") == FAVORITES:
            return set(playlist.get("movies", []))
    return set()


@app.route("/movies/<int:movie_id>/favorite", methods=["POST"])
@login_required
def toggle_favorite(movie_id):
    path = f"/api/v1/users/{current_user()['id']}/favorites/{movie_id}"
    api("DELETE" if request.form.get("action") == "remove" else "PUT", path)
    destination = request.form.get("next", "")
    if destination.startswith("/") and not destination.startswith("//"):
        return redirect(destination)
    return redirect(url_for("movie_details", movie_id=movie_id))


@app.route("/movies/<int:movie_id>/watch")
def watch_movie(movie_id):
    movie = api("GET", f"/api/v1/movies/{movie_id}")
    return render_template("watch.html", movie=movie)


@app.route("/manage/movies/add", methods=["GET", "POST"])
@admin_required
def add_movie():
    error = None
    movie = None
    if request.method == "POST":
        try:
            api("POST", "/api/v1/movies", json=movie_from_form())
            return redirect(url_for("manage"))
        except ValueError as validation_error:
            error = str(validation_error)
        except ApiError as api_error:
            if api_error.status != 400:
                raise
            error = api_error.message
        movie = request.form.to_dict()
    return render_template("movie_form.html", movie=movie, error=error, page_title="Add movie")


@app.route("/manage/movies/<int:movie_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_movie(movie_id):
    movie = api("GET", f"/api/v1/movies/{movie_id}")

    error = None
    if request.method == "POST":
        try:
            api("PATCH", f"/api/v1/movies/{movie_id}", json=movie_from_form())
            return redirect(url_for("manage"))
        except ValueError as validation_error:
            error = str(validation_error)
        except ApiError as api_error:
            if api_error.status != 400:
                raise
            error = api_error.message
        movie = {**movie, **request.form.to_dict()}
    return render_template("movie_form.html", movie=movie, error=error, page_title="Edit movie")


@app.route("/manage/movies/<int:movie_id>/delete", methods=["POST"])
@admin_required
def delete_movie(movie_id):
    api("DELETE", f"/api/v1/movies/{movie_id}")
    return redirect(url_for("manage"))


@app.route("/manage/movies/<int:movie_id>/refresh", methods=["POST"])
@admin_required
def refresh_movie(movie_id):
    try:
        movie = api("POST", f"/api/v1/movies/{movie_id}/refresh")
        flash(f"\"{movie['title']}\" was updated from OMDb.")
    except ApiError as api_error:
        if api_error.status not in (404, 409, 502, 503):
            raise
        flash(api_error.message, "error")
    return redirect(url_for("manage"))


@app.route("/manage/omdb")
@admin_required
def omdb_search():
    query = request.args.get("q", "").strip()
    results, error = None, None
    if query:
        try:
            results = api("GET", "/api/v1/omdb/search", params={"q": query})
        except ApiError as api_error:
            if api_error.status not in (400, 502, 503):
                raise
            error = api_error.message
    return render_template("omdb.html", query=query, results=results, error=error)


@app.route("/manage/omdb/import", methods=["POST"])
@admin_required
def omdb_import():
    try:
        movie = api("POST", "/api/v1/movies/import", json={"imdb_id": request.form.get("imdb_id", "")})
        flash(f"\"{movie['title']}\" was added to the catalog.")
    except ApiError as api_error:
        if api_error.status not in (400, 404, 409, 502, 503):
            raise
        flash(api_error.message, "error")
    return redirect(url_for("omdb_search", q=request.form.get("q", "")))


@app.route("/manage/users/<int:user_id>/role", methods=["POST"])
@admin_required
def change_user_role(user_id):
    api("PATCH", f"/api/v1/users/{user_id}", json={"role": request.form.get("role", "")})
    return redirect(url_for("manage"))


@app.route("/manage/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def delete_user(user_id):
    api("DELETE", f"/api/v1/users/{user_id}")
    return redirect(url_for("manage"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        login_value = request.form.get("login", "")
        try:
            user = api(
                "POST",
                "/api/v1/auth/login",
                json={"login": login_value, "password": request.form.get("password", "")},
            )
        except ApiError as api_error:
            if api_error.status not in (400, 401):
                raise
            error = "Incorrect login or password."
        else:
            token = csrf_token()
            session.clear()
            session["csrf_token"] = token
            session["token"] = user["token"]
            destination = request.args.get("next", "")
            if destination.startswith("/") and not destination.startswith("//"):
                return redirect(destination)
            return redirect(url_for("home"))

    return render_template("login.html", error=error)


@app.route("/signup", methods=["GET", "POST"])
def signup():
    error = None
    if request.method == "POST":
        login_value = request.form.get("login", "").strip()
        try:
            api(
                "POST",
                "/api/v1/auth/signup",
                json={
                    "login": login_value,
                    "username": request.form.get("username", "").strip(),
                    "password": request.form.get("password", ""),
                },
            )
        except ApiError as api_error:
            if api_error.status not in (400, 409):
                raise
            error = api_error.message
        else:
            return redirect(url_for("login"))

    return render_template("signup.html", error=error, form=request.form)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
