import json
import os
import secrets
from functools import wraps
from pathlib import Path

from flask import Flask, abort, render_template, request, redirect, url_for, session
 
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

DATA_DIR = Path(__file__).resolve().parent / "data"


def load_users():
    with (DATA_DIR / "users.json").open(encoding="utf-8") as f:
        data = json.load(f)
    return {
        user["login"]: {
            "id": user.get("id_user"),
            "username": user["username"],
            "password": user["passwd"],
            "role": user["role"],
            "playlists": user.get("playlist", []),
        }
        for user in data["user"]
    }


users = load_users()
    
def load_movies():
    with (DATA_DIR / "movies.json").open(encoding="utf-8") as f:
        data = json.load(f)
    return data["movies"]


def save_movies(movies):
    with (DATA_DIR / "movies.json").open("w", encoding="utf-8") as f:
        json.dump({"movies": movies}, f, ensure_ascii=False, indent=2)


def current_user():
    return users.get(session.get("login"))


def admin_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user = current_user()
        if user is None:
            session.clear()
            return redirect(url_for("login", next=request.path))
        if user.get("role") != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped_view


@app.context_processor
def inject_current_user():
    user = current_user()
    if user is None:
        return {"current_user": None}
    return {
        "current_user": {
            "username": user.get("username"),
            "role": user.get("role"),
        }
    }


def movie_from_form(existing=None):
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
        **(existing or {}),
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
    movies = load_movies()
    query = request.args.get("q", "").strip()
    if query:
        normalized_query = query.casefold()
        movies = [
            movie for movie in movies
            if normalized_query in " ".join(
                [
                    str(movie.get("title", "")),
                    str(movie.get("director", "")),
                    str(movie.get("date", "")),
                    str(movie.get("synopsis", "")),
                    " ".join(movie.get("genres", [])),
                    " ".join(movie.get("cast", [])),
                ]
            ).casefold()
        ]
    return render_template("home.html", movies=movies, query=query)

@app.route("/profile", methods=["GET", "POST"])
def profile():
    login = session.get("login")
    user = users.get(login)
    if user is None:
        session.clear()
        return redirect(url_for("login"))
    return render_template("profile.html", user=user, login=login)


@app.route("/manage")
@admin_required
def manage():
    movie_list = load_movies()
    user_list = [
        {"login": login, "username": user["username"], "role": user["role"]}
        for login, user in users.items()
    ]
    return render_template("manage.html", movies=movie_list, users=user_list)


@app.route("/movies/<movie_id>")
def movie_details(movie_id):
    movie = next((item for item in load_movies() if str(item.get("id_film")) == movie_id), None)
    if movie is None:
        abort(404)
    return render_template("movie_details.html", movie=movie)


@app.route("/movies/<movie_id>/watch")
def watch_movie(movie_id):
    movie = next((item for item in load_movies() if str(item.get("id_film")) == movie_id), None)
    if movie is None:
        abort(404)
    return render_template("watch.html", movie=movie)


@app.route("/manage/movies/add", methods=["GET", "POST"])
@admin_required
def add_movie():
    error = None
    movie = None
    if request.method == "POST":
        try:
            movies = load_movies()
            numeric_ids = [int(movie["id_film"]) for movie in movies if str(movie.get("id_film", "")).isdigit()]
            movie = movie_from_form()
            movie["id_film"] = str(max(numeric_ids, default=0) + 1)
            movies.append(movie)
            save_movies(movies)
            return redirect(url_for("manage"))
        except ValueError as validation_error:
            error = str(validation_error)
            movie = request.form.to_dict()
    return render_template("movie_form.html", movie=movie, error=error, page_title="Add movie")


@app.route("/manage/movies/<movie_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_movie(movie_id):
    movies = load_movies()
    movie = next((item for item in movies if str(item.get("id_film")) == movie_id), None)
    if movie is None:
        abort(404)

    error = None
    if request.method == "POST":
        try:
            updated_movie = movie_from_form(movie)
            movies[movies.index(movie)] = updated_movie
            save_movies(movies)
            return redirect(url_for("manage"))
        except ValueError as validation_error:
            error = str(validation_error)
            movie = {**movie, **request.form}
    return render_template("movie_form.html", movie=movie, error=error, page_title="Edit movie")


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        login = request.form.get("login")
        password = request.form.get("password")

        user = users.get(login)
        if user is None or user["password"] != password:
            error = "Incorrect login or password."
        else:
            session["login"] = login
            destination = request.args.get("next", "")
            if destination.startswith("/") and not destination.startswith("//"):
                return redirect(destination)
            return redirect(url_for("home"))

    return render_template("login.html", error=error)
 
@app.route("/signup", methods=["GET", "POST"])
def signup():
    error = None
    if request.method == "POST":
        username = request.form.get("username")
        login = request.form.get("login") or request.form.get("email")
        password = request.form.get("password")

        if login in users:
            error = "An account already exists with this login."
        else:
            users[login] = {
                "username": username,
                "password": password,
                "role": "subscriber",
                "playlists": [],
            }
            return redirect(url_for("login"))

    return render_template("signup.html", error=error)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
