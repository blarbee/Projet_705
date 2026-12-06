"""Fills the database with a few test movies.

Set the Mongo credentials in `.env`, then run:
    python3 -m pip install -r requirements.txt
    docker compose -f docker-compose.dev.yml up -d
    set -a; . ./.env; set +a; python3 seed.py
"""
import db

STARTER_MOVIES = [
    {
        "id_film": "1",
        "title": "Inception",
        "date": 2010,
        "duration_min": 148,
        "genres": ["Science-fiction", "Thriller"],
        "director": "Christopher Nolan",
        "cast": ["Leonardo DiCaprio", "Joseph Gordon-Levitt", "Elliot Page"],
        "rating": 4.5,
        "synopsis": "A thief who infiltrates dreams must plant an idea in a CEO's mind.",
        "poster_url": "https://example.com/posters/inception.jpg",
    },
    {
        "id_film": "2",
        "title": "The Matrix",
        "date": 1999,
        "duration_min": 136,
        "genres": ["Science-fiction", "Action"],
        "director": "The Wachowskis",
        "cast": ["Keanu Reeves", "Laurence Fishburne", "Carrie-Anne Moss"],
        "rating": 4.8,
        "synopsis": "A hacker discovers that reality as he knows it is a simulation.",
        "poster_url": "https://example.com/posters/matrix.jpg",
    },
    {
        "id_film": "3",
        "title": "Interstellar",
        "date": 2014,
        "duration_min": 169,
        "genres": ["Science-fiction", "Drama"],
        "director": "Christopher Nolan",
        "cast": ["Matthew McConaughey", "Anne Hathaway", "Jessica Chastain"],
        "rating": 4.6,
        "synopsis": "A team of explorers travels through a wormhole to save humanity.",
        "poster_url": "https://example.com/posters/interstellar.jpg",
    },
]


def main():
    db.create_indexes()

    for m in STARTER_MOVIES:
        if db.movies.find_one({"id_film": m["id_film"]}):
            print(f"Already present: {m['title']}")
            continue

        db.movies.insert_one(m)
        print(f"Added: {m['title']}")


if __name__ == "__main__":
    main()