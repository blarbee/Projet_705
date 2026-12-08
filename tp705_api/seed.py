"""Fills the database with a few test movies.
Run with: docker compose -f docker-compose.dev.yml exec api python seed.py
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

    # Moves the "movies" counter past every existing id, otherwise the next
    # movie added through the API gets id 1 and hits the unique index.
    highest = 0
    for movie in db.movies.find({}, {"id": 1, "id_film": 1}):
        for value in (movie.get("id"), movie.get("id_film")):
            if str(value).isdigit():
                highest = max(highest, int(value))
    db.counters.update_one({"_id": "movies"}, {"$max": {"value": highest}}, upsert=True)
    print(f"Movie counter is now at least {highest}")


if __name__ == "__main__":
    main()